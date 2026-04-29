import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import * as elbv2 from 'aws-cdk-lib/aws-elasticloadbalancingv2';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as kms from 'aws-cdk-lib/aws-kms';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as rds from 'aws-cdk-lib/aws-rds';
import * as elasticache from 'aws-cdk-lib/aws-elasticache';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';
import { SERVICES, ServiceSpec } from '../config/services';

export interface EcsStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
  vpc: ec2.IVpc;
  kmsKey: kms.IKey;
  taskRole: iam.IRole;
  ecrRepos: Record<string, ecr.IRepository>;
  dbCluster: rds.IDatabaseCluster;
  dbSecret: secretsmanager.ISecret;
  dbSecurityGroup: ec2.ISecurityGroup;
  redis: elasticache.CfnReplicationGroup;
  redisSecurityGroup: ec2.ISecurityGroup;
  dynamoTables: {
    auditEvents: dynamodb.ITable;
    notifications: dynamodb.ITable;
    costTracking: dynamodb.ITable;
  };
  artifactsBucket: s3.IBucket;
  dataBucket: s3.IBucket;
  agentcoreRole: iam.IRole;
}

export class EcsStack extends cdk.Stack {
  public readonly cluster: ecs.Cluster;
  public readonly alb: elbv2.ApplicationLoadBalancer;
  public readonly albDnsName: string;
  public readonly albSecurityGroup: ec2.SecurityGroup;
  public readonly services: Record<string, ecs.FargateService>;

  constructor(scope: Construct, id: string, props: EcsStackProps) {
    super(scope, id, props);
    const { cfg, vpc, kmsKey, taskRole, ecrRepos,
      dbCluster, dbSecret, dbSecurityGroup, redis, redisSecurityGroup,
      dynamoTables, artifactsBucket, dataBucket, agentcoreRole } = props;

    // Execution role lives here (same stack as log groups) to avoid cycles.
    const executionRole = new iam.Role(this, 'EcsExecutionRole', {
      roleName: `a2tw-${cfg.envName}-ecs-exec`,
      assumedBy: new iam.ServicePrincipal('ecs-tasks.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AmazonECSTaskExecutionRolePolicy'),
      ],
    });
    executionRole.addToPolicy(new iam.PolicyStatement({
      actions: ['secretsmanager:GetSecretValue'],
      resources: [`arn:aws:secretsmanager:${cfg.region}:${cdk.Stack.of(this).account}:secret:a2tw/${cfg.envName}/*`],
    }));
    executionRole.addToPolicy(new iam.PolicyStatement({
      actions: ['kms:Decrypt'],
      resources: [kmsKey.keyArn],
    }));
    // dbSecret lives in the Database stack. Grant by ARN directly — do NOT use
    // `dbSecret.grantRead(executionRole)`, which would also patch the Security
    // stack's KMS key policy (cross-stack cycle).
    executionRole.addToPolicy(new iam.PolicyStatement({
      actions: ['secretsmanager:GetSecretValue', 'secretsmanager:DescribeSecret'],
      resources: [dbSecret.secretArn],
    }));

    this.services = {};
    const targetGroups: Record<string, elbv2.ApplicationTargetGroup> = {};

    // --- Cluster ---
    this.cluster = new ecs.Cluster(this, 'Cluster', {
      clusterName: `a2tw-${cfg.envName}`,
      vpc,
      containerInsights: cfg.ecs.containerInsights,
      enableFargateCapacityProviders: true,
    });

    // --- ALB (internet-facing; see comment on `this.alb` below for context) ---
    const albSg = new ec2.SecurityGroup(this, 'AlbSG', {
      vpc,
      description: 'ALB ingress from internet',
      allowAllOutbound: true,
    });
    albSg.addIngressRule(
      ec2.Peer.anyIpv4(),
      ec2.Port.tcp(80),
      'HTTP from anywhere',
    );
    this.albSecurityGroup = albSg;

    // ALB is internet-facing on public subnets (matches deployed state).
    // A planned move to internal ALB + CloudFront VPC Origin lives on a
    // branch but has NOT been deployed — flipping this to internetFacing:false
    // triggers full replacement of the ALB, listener, rules, and SG ingress.
    // Keep public until CloudFront VPC Origin rollout is scheduled.
    this.alb = new elbv2.ApplicationLoadBalancer(this, 'Alb', {
      loadBalancerName: `a2tw-${cfg.envName}`,
      vpc,
      internetFacing: true,
      vpcSubnets: { subnetType: ec2.SubnetType.PUBLIC },
      securityGroup: albSg,
      // 300s covers the deployment-events SSE stream (agentcore-deploy
      // can idle for ~2min between substeps). Was set manually in the
      // console originally; codified here so subsequent CDK deploys
      // don't revert it to the 60s default.
      idleTimeout: cdk.Duration.seconds(300),
    });
    this.albDnsName = this.alb.loadBalancerDnsName;

    const listener = this.alb.addListener('HttpListener', {
      port: 80,
      protocol: elbv2.ApplicationProtocol.HTTP,
      defaultAction: elbv2.ListenerAction.fixedResponse(404, {
        contentType: 'text/plain',
        messageBody: 'not found',
      }),
    });

    // --- Service SG (shared by all 8 services) ---
    const serviceSg = new ec2.SecurityGroup(this, 'ServiceSG', {
      vpc,
      description: 'A2TW ECS service SG',
      allowAllOutbound: true,
    });
    // ALB -> services
    serviceSg.connections.allowFrom(albSg, ec2.Port.tcpRange(8001, 8008), 'ALB to services');
    // Services -> DB & Redis: add ingress rules as raw Cfn resources on the
    // remote SGs to avoid bidirectional stack references (CDK's
    // `.connections.allowFrom` mutates both sides).
    new ec2.CfnSecurityGroupIngress(this, 'DbIngressFromServices', {
      groupId: dbSecurityGroup.securityGroupId,
      ipProtocol: 'tcp',
      fromPort: 5432,
      toPort: 5432,
      sourceSecurityGroupId: serviceSg.securityGroupId,
      description: 'ECS services to Aurora',
    });
    new ec2.CfnSecurityGroupIngress(this, 'RedisIngressFromServices', {
      groupId: redisSecurityGroup.securityGroupId,
      ipProtocol: 'tcp',
      fromPort: 6379,
      toPort: 6379,
      sourceSecurityGroupId: serviceSg.securityGroupId,
      description: 'ECS services to Redis',
    });
    // Service-to-service (internal URLs resolve via ALB, but keep for future CloudMap wiring)
    serviceSg.connections.allowFrom(serviceSg, ec2.Port.tcpRange(8001, 8008), 'service-to-service');

    // --- Shared env for all services ---
    const baseEnv = this.buildBaseEnv(cfg, artifactsBucket, dataBucket, agentcoreRole);
    const dbHost = dbCluster.clusterEndpoint.hostname;
    const dbPort = cdk.Token.asString(dbCluster.clusterEndpoint.port);

    // --- One log group per service ---
    for (const svc of SERVICES) {
      const logGroup = new logs.LogGroup(this, `Logs-${svc.name}`, {
        logGroupName: `/ecs/a2tw-${cfg.envName}/${svc.name}`,
        retention: mapRetention(cfg.logs.retentionDays),
        removalPolicy: cfg.envName === 'prod' ? cdk.RemovalPolicy.RETAIN : cdk.RemovalPolicy.DESTROY,
      });

      const taskDef = new ecs.FargateTaskDefinition(this, `TaskDef-${svc.name}`, {
        family: `a2tw-${cfg.envName}-${svc.name}`,
        cpu: cfg.ecs.cpu,
        memoryLimitMiB: cfg.ecs.memoryMiB,
        taskRole,
        executionRole,
      });

      const container = taskDef.addContainer('app', {
        containerName: svc.name,
        image: ecs.ContainerImage.fromEcrRepository(ecrRepos[svc.name], `${cfg.envName}-latest`),
        logging: ecs.LogDrivers.awsLogs({ streamPrefix: svc.name, logGroup }),
        environment: {
          ...baseEnv,
          A2TW_SERVICE_NAME: svc.name,
          A2TW_SERVICE_PORT: String(svc.port),
          A2TW_PG_HOST: dbHost,
          A2TW_PG_PORT: dbPort,
          A2TW_PG_DATABASE: 'agent2theworld',
          A2TW_REDIS_URL: `redis://${redis.attrPrimaryEndPointAddress}:${redis.attrPrimaryEndPointPort}/0`,
        },
        secrets: {
          A2TW_PG_USER: ecs.Secret.fromSecretsManager(dbSecret, 'username'),
          A2TW_PG_PASSWORD: ecs.Secret.fromSecretsManager(dbSecret, 'password'),
        },
        portMappings: [{ containerPort: svc.port, protocol: ecs.Protocol.TCP }],
        healthCheck: {
          command: ['CMD-SHELL', `python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:${svc.port}${svc.healthCheckPath}', timeout=3).status==200 else 1)"`],
          interval: cdk.Duration.seconds(30),
          timeout: cdk.Duration.seconds(5),
          retries: 3,
          startPeriod: cdk.Duration.seconds(60),
        },
      });

      const fargate = new ecs.FargateService(this, `Svc-${svc.name}`, {
        serviceName: svc.name,
        cluster: this.cluster,
        taskDefinition: taskDef,
        desiredCount: cfg.ecs.desiredCount,
        securityGroups: [serviceSg],
        vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
        assignPublicIp: false,
        healthCheckGracePeriod: cdk.Duration.seconds(120),
        circuitBreaker: { rollback: true },
        enableExecuteCommand: cfg.envName !== 'prod',
      });

      const scaling = fargate.autoScaleTaskCount({
        minCapacity: cfg.ecs.desiredCount,
        maxCapacity: cfg.ecs.maxCount,
      });
      scaling.scaleOnCpuUtilization(`${svc.name}-cpu-scale`, {
        targetUtilizationPercent: 70,
        scaleInCooldown: cdk.Duration.minutes(5),
        scaleOutCooldown: cdk.Duration.minutes(2),
      });

      // --- Target group + listener rule ---
      const tg = new elbv2.ApplicationTargetGroup(this, `TG-${svc.name}`, {
        targetGroupName: `a2tw-${cfg.envName}-${svc.name}`.substring(0, 32),
        vpc,
        port: svc.port,
        protocol: elbv2.ApplicationProtocol.HTTP,
        targetType: elbv2.TargetType.IP,
        healthCheck: {
          path: svc.healthCheckPath,
          interval: cdk.Duration.seconds(30),
          timeout: cdk.Duration.seconds(5),
          healthyThresholdCount: 2,
          unhealthyThresholdCount: 3,
          healthyHttpCodes: '200',
        },
        deregistrationDelay: cdk.Duration.seconds(20),
      });
      fargate.attachToApplicationTargetGroup(tg);
      targetGroups[svc.name] = tg;

      // ALB limits each pathPatterns condition to 5 values. Chunk into multiple
      // conditions (OR-ed within a single rule) when a service has more than 5.
      const chunks: string[][] = [];
      for (let i = 0; i < svc.pathPatterns.length; i += 5) {
        chunks.push(svc.pathPatterns.slice(i, i + 5));
      }
      chunks.forEach((chunk, idx) => {
        listener.addAction(`Rule-${svc.name}-${idx}`, {
          priority: svc.priority + idx,
          conditions: [elbv2.ListenerCondition.pathPatterns(chunk)],
          action: elbv2.ListenerAction.forward([tg]),
        });
      });

      this.services[svc.name] = fargate;
    }

    // identity service owns /health — low-priority rule so individual services can still
    // advertise their own /health to the ALB target-group probes without collision.
    listener.addAction('HealthRule', {
      priority: 5,
      conditions: [elbv2.ListenerCondition.pathPatterns(['/health', '/healthz'])],
      action: elbv2.ListenerAction.forward([targetGroups['identity']]),
    });

    // DynamoDB / S3 / KMS permissions are granted by name-pattern in the Security
    // stack (avoids a cross-stack dependency cycle). The references below just
    // prevent "unused variable" errors and document intent.
    void dynamoTables; void artifactsBucket; void dataBucket; void kmsKey;

    // --- Migration task definition (run-once via aws ecs run-task) ---
    this.buildMigrationTaskDef(cfg, dbHost, dbPort, dbSecret, executionRole, taskRole);

    new cdk.CfnOutput(this, 'AlbDnsName', { value: this.albDnsName, exportName: `a2tw-${cfg.envName}-AlbDnsName` });
    new cdk.CfnOutput(this, 'ClusterName', { value: this.cluster.clusterName });
  }

  private buildBaseEnv(
    cfg: EnvConfig,
    artifactsBucket: s3.IBucket,
    dataBucket: s3.IBucket,
    agentcoreRole: iam.IRole,
  ): Record<string, string> {
    // internal service discovery: all services share the same ALB, path-routed.
    const internalBase = 'http://localhost'; // overridden below via ALB DNS after stack deploy
    // Since service-to-service calls happen through the ALB, point at the ALB DNS.
    // We use Token.asString so CDK resolves to the real DNS at deploy time.
    const albUrl = `http://${this.alb.loadBalancerDnsName}`;

    return {
      A2TW_ENVIRONMENT: cfg.envName,
      A2TW_LOG_LEVEL: cfg.envName === 'prod' ? 'INFO' : 'DEBUG',

      A2TW_BEDROCK_REGION: cfg.region,
      A2TW_BEDROCK_CATALOG_LIVE: 'true',
      A2TW_BEDROCK_GUARDRAIL_ENABLED: 'true',

      A2TW_DYNAMO_REGION: cfg.region,
      A2TW_DYNAMO_TABLE_PREFIX: `a2tw-${cfg.envName}`,
      A2TW_DYNAMO_ENDPOINT: '', // empty = use default AWS endpoint

      A2TW_S3_REGION: cfg.region,
      A2TW_S3_ENDPOINT: '',
      A2TW_LOCALSTACK_ENDPOINT: '',

      A2TW_DEPLOYMENT_ARTIFACTS_BUCKET: artifactsBucket.bucketName,
      A2TW_DATA_BUCKET: dataBucket.bucketName,
      A2TW_AGENTCORE_ROLE_ARN: agentcoreRole.roleArn,
      // Dept-gateway manager reads this to create per-department gateways.
      // Reusing the same role in dev; prod may separate gateway role from
      // runtime role for tighter scoping.
      A2TW_AGENTCORE_GATEWAY_ROLE_ARN: agentcoreRole.roleArn,
      A2TW_AGENTCORE_ENDPOINT_URL: '',
      A2TW_BEDROCK_ENDPOINT_URL: '',

      // Dept-admin workstation (Phase 2-4). Allow-list of org AWS accounts for
      // ARN confused-deputy defense. The source bucket is reused as the tool
      // coder's workspace bucket + CodeBuild output — narrow IAM scoping on
      // the CodeBuild project keeps this safe (see
      // services/deployment/codebuild/bootstrap-tool-lambda-codebuild.sh).
      A2TW_ORG_AWS_ACCOUNT_IDS: this.account,
      A2TW_TOOL_CODER_BUCKET: artifactsBucket.bucketName,
      A2TW_TOOL_LAMBDA_BUILD_OUTPUT_BUCKET: artifactsBucket.bucketName,
      A2TW_TOOL_LAMBDA_CODEBUILD_PROJECT: 'a2tw-tool-lambda-build',
      A2TW_AGENT_RUNTIME_CODEBUILD_PROJECT: `a2tw-${cfg.envName}-agent-runtime-build`,
      A2TW_AGENT_RUNTIME_BUNDLES_PREFIX: 'runtime-bundles',
      // Execution role must be created out-of-band by
      // services/deployment/codebuild/bootstrap-tool-lambda-codebuild.sh.
      // Leaving empty here defers resolution to service startup, which will
      // fail loudly if a dept admin tries to deploy before the role exists.
      A2TW_TOOL_LAMBDA_EXECUTION_ROLE_ARN: `arn:aws:iam::${this.account}:role/a2tw-dept-tool-execution-role`,

      A2TW_IDENTITY_SERVICE_URL: albUrl,
      A2TW_CREDENTIAL_SERVICE_URL: albUrl,
      A2TW_CORE_DOMAIN_SERVICE_URL: albUrl,
      A2TW_SYSTEM_GENERATOR_SERVICE_URL: albUrl,
      A2TW_DEPLOYMENT_SERVICE_URL: albUrl,
      A2TW_GUARDRAIL_SERVICE_URL: albUrl,
      A2TW_OBSERVABILITY_SERVICE_URL: albUrl,
      A2TW_AUDIT_SERVICE_URL: albUrl,
      // Phase 5.1c: system-generator reads this for escalate_to_admin.
      // It's the same ALB — audit-governance lives under /api/v1/
      // like every other service — but the Pydantic field is separate
      // so a future split-stack can override it.
      A2TW_AUDIT_GOVERNANCE_SERVICE_URL: albUrl,
    };
  }

  private buildMigrationTaskDef(
    cfg: EnvConfig,
    dbHost: string,
    dbPort: string,
    dbSecret: secretsmanager.ISecret,
    executionRole: iam.IRole,
    taskRole: iam.IRole,
  ): ecs.FargateTaskDefinition {
    const logGroup = new logs.LogGroup(this, 'MigrationLogs', {
      logGroupName: `/ecs/a2tw-${cfg.envName}/migration`,
      retention: mapRetention(cfg.logs.retentionDays),
      removalPolicy: cfg.envName === 'prod' ? cdk.RemovalPolicy.RETAIN : cdk.RemovalPolicy.DESTROY,
    });

    const taskDef = new ecs.FargateTaskDefinition(this, 'MigrationTaskDef', {
      family: `a2tw-${cfg.envName}-migration`,
      cpu: 512,
      memoryLimitMiB: 1024,
      taskRole,
      executionRole,
    });

    // Use a known public Postgres client image so we don't depend on our own ECR build
    taskDef.addContainer('migration', {
      containerName: 'migration',
      image: ecs.ContainerImage.fromRegistry('public.ecr.aws/docker/library/postgres:16-alpine'),
      logging: ecs.LogDrivers.awsLogs({ streamPrefix: 'migration', logGroup }),
      environment: {
        PGHOST: dbHost,
        PGPORT: dbPort,
        PGDATABASE: 'agent2theworld',
      },
      secrets: {
        PGUSER: ecs.Secret.fromSecretsManager(dbSecret, 'username'),
        PGPASSWORD: ecs.Secret.fromSecretsManager(dbSecret, 'password'),
      },
      // Default command is a no-op; overridden at run-task time with psql commands.
      command: ['sh', '-c', 'echo "migration task — override command via run-task"; exit 0'],
    });

    new cdk.CfnOutput(this, 'MigrationTaskDefArn', { value: taskDef.taskDefinitionArn });
    return taskDef;
  }
}

function mapRetention(days: number): logs.RetentionDays {
  if (days <= 1) return logs.RetentionDays.ONE_DAY;
  if (days <= 7) return logs.RetentionDays.ONE_WEEK;
  if (days <= 14) return logs.RetentionDays.TWO_WEEKS;
  if (days <= 30) return logs.RetentionDays.ONE_MONTH;
  if (days <= 60) return logs.RetentionDays.TWO_MONTHS;
  if (days <= 90) return logs.RetentionDays.THREE_MONTHS;
  if (days <= 180) return logs.RetentionDays.SIX_MONTHS;
  return logs.RetentionDays.ONE_YEAR;
}
