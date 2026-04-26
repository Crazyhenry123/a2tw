import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as rds from 'aws-cdk-lib/aws-rds';
import * as elasticache from 'aws-cdk-lib/aws-elasticache';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as kms from 'aws-cdk-lib/aws-kms';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';

export interface DatabaseStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
  vpc: ec2.IVpc;
  kmsKey: kms.IKey;
  // True if the VPC has a PRIVATE_ISOLATED tier. When false (imported VPCs
  // that only provide public + private_with_egress), we fall back to the
  // egress-enabled tier for Aurora + Redis. Network-wise the DB is still
  // restricted to SG-level ingress from ECS tasks, so this is safe.
  hasIsolatedSubnets: boolean;
}

export class DatabaseStack extends cdk.Stack {
  public readonly dbCluster: rds.DatabaseCluster;
  public readonly dbSecret: secretsmanager.ISecret;
  public readonly dbSecurityGroup: ec2.SecurityGroup;
  public readonly redis: elasticache.CfnReplicationGroup;
  public readonly redisSecurityGroup: ec2.SecurityGroup;
  public readonly redisEndpoint: string;
  public readonly dynamoTables: {
    auditEvents: dynamodb.Table;
    notifications: dynamodb.Table;
    costTracking: dynamodb.Table;
  };

  constructor(scope: Construct, id: string, props: DatabaseStackProps) {
    super(scope, id, props);
    const { cfg, vpc, kmsKey, hasIsolatedSubnets } = props;

    const removal = cfg.envName === 'prod' ? cdk.RemovalPolicy.RETAIN : cdk.RemovalPolicy.DESTROY;
    const dataSubnetType = hasIsolatedSubnets
      ? ec2.SubnetType.PRIVATE_ISOLATED
      : ec2.SubnetType.PRIVATE_WITH_EGRESS;

    // --- Aurora PostgreSQL Serverless v2 ---
    this.dbSecurityGroup = new ec2.SecurityGroup(this, 'AuroraSG', {
      vpc,
      description: 'Aurora ingress from ECS tasks',
      allowAllOutbound: false,
    });

    this.dbCluster = new rds.DatabaseCluster(this, 'AuroraCluster', {
      clusterIdentifier: `a2tw-${cfg.envName}`,
      engine: rds.DatabaseClusterEngine.auroraPostgres({
        version: rds.AuroraPostgresEngineVersion.VER_16_6,
      }),
      credentials: rds.Credentials.fromGeneratedSecret('a2tw_admin', {
        secretName: `a2tw/${cfg.envName}/db/master`,
        // Intentionally use AWS-managed KMS key for the DB secret: using the
        // custom stack KMS key here creates a cross-stack cycle because
        // ecs.Secret.fromSecretsManager auto-grants decrypt on the key.
      }),
      defaultDatabaseName: 'agent2theworld',
      vpc,
      vpcSubnets: { subnetType: dataSubnetType },
      securityGroups: [this.dbSecurityGroup],
      storageEncrypted: true,
      storageEncryptionKey: kmsKey,
      backup: { retention: cdk.Duration.days(cfg.aurora.backupRetentionDays) },
      removalPolicy: removal,
      deletionProtection: cfg.envName === 'prod',
      serverlessV2MinCapacity: cfg.aurora.minAcu,
      serverlessV2MaxCapacity: cfg.aurora.maxAcu,
      writer: rds.ClusterInstance.serverlessV2('Writer'),
      readers: cfg.envName === 'prod'
        ? [rds.ClusterInstance.serverlessV2('Reader', { scaleWithWriter: true })]
        : [],
    });

    this.dbSecret = this.dbCluster.secret!;

    // --- ElastiCache Redis ---
    this.redisSecurityGroup = new ec2.SecurityGroup(this, 'RedisSG', {
      vpc,
      description: 'Redis ingress from ECS tasks',
      allowAllOutbound: false,
    });

    const redisSubnetGroup = new elasticache.CfnSubnetGroup(this, 'RedisSubnetGroup', {
      description: 'A2TW Redis subnets',
      subnetIds: vpc.selectSubnets({ subnetType: dataSubnetType }).subnetIds,
      cacheSubnetGroupName: `a2tw-${cfg.envName}-redis`,
    });

    this.redis = new elasticache.CfnReplicationGroup(this, 'Redis', {
      replicationGroupId: `a2tw-${cfg.envName}-redis`,
      replicationGroupDescription: `A2TW ${cfg.envName} Redis`,
      engine: 'redis',
      cacheNodeType: cfg.redis.nodeType,
      numCacheClusters: cfg.redis.numNodes,
      automaticFailoverEnabled: cfg.redis.numNodes > 1,
      cacheSubnetGroupName: redisSubnetGroup.ref,
      securityGroupIds: [this.redisSecurityGroup.securityGroupId],
      atRestEncryptionEnabled: true,
      transitEncryptionEnabled: false, // plaintext Redis inside VPC; enable if compliance requires
      port: 6379,
    });
    this.redis.addDependency(redisSubnetGroup);

    this.redisEndpoint = this.redis.attrPrimaryEndPointAddress;

    // --- DynamoDB tables ---
    const commonTableProps = {
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      encryption: dynamodb.TableEncryption.CUSTOMER_MANAGED,
      encryptionKey: kmsKey,
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: cfg.envName !== 'dev' },
      removalPolicy: removal,
    };

    this.dynamoTables = {
      auditEvents: new dynamodb.Table(this, 'AuditEvents', {
        tableName: `a2tw-${cfg.envName}-audit-events`,
        partitionKey: { name: 'pk', type: dynamodb.AttributeType.STRING },
        sortKey: { name: 'sk', type: dynamodb.AttributeType.STRING },
        timeToLiveAttribute: 'ttl',
        ...commonTableProps,
      }),
      notifications: new dynamodb.Table(this, 'Notifications', {
        tableName: `a2tw-${cfg.envName}-notifications`,
        partitionKey: { name: 'user_id', type: dynamodb.AttributeType.STRING },
        sortKey: { name: 'created_at', type: dynamodb.AttributeType.STRING },
        timeToLiveAttribute: 'ttl',
        ...commonTableProps,
      }),
      costTracking: new dynamodb.Table(this, 'CostTracking', {
        tableName: `a2tw-${cfg.envName}-cost-tracking`,
        partitionKey: { name: 'scope', type: dynamodb.AttributeType.STRING },
        sortKey: { name: 'timestamp', type: dynamodb.AttributeType.STRING },
        ...commonTableProps,
      }),
    };
    this.dynamoTables.auditEvents.addGlobalSecondaryIndex({
      indexName: 'by-user',
      partitionKey: { name: 'user_id', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'timestamp', type: dynamodb.AttributeType.STRING },
    });

    new cdk.CfnOutput(this, 'DbClusterEndpoint', { value: this.dbCluster.clusterEndpoint.hostname });
    new cdk.CfnOutput(this, 'DbSecretArn', { value: this.dbSecret.secretArn });
    new cdk.CfnOutput(this, 'RedisPrimaryEndpoint', { value: this.redisEndpoint });
  }
}
