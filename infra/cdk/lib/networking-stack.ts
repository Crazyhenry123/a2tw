import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';

export interface NetworkingStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
}

export class NetworkingStack extends cdk.Stack {
  public readonly vpc: ec2.IVpc;
  public readonly hasIsolatedSubnets: boolean;

  constructor(scope: Construct, id: string, props: NetworkingStackProps) {
    super(scope, id, props);
    const { cfg } = props;

    if (cfg.vpc.importVpcId) {
      // --- Import existing VPC ---
      const azs = cfg.vpc.importAvailabilityZones ?? [];
      const pub = cfg.vpc.importPublicSubnetIds ?? [];
      const priv = cfg.vpc.importPrivateSubnetIds ?? [];
      const iso = cfg.vpc.importIsolatedSubnetIds ?? [];
      if (azs.length === 0 || priv.length === 0) {
        throw new Error('importVpcId set but importAvailabilityZones / importPrivateSubnetIds missing');
      }
      this.vpc = ec2.Vpc.fromVpcAttributes(this, 'Vpc', {
        vpcId: cfg.vpc.importVpcId,
        availabilityZones: azs,
        publicSubnetIds: pub.length > 0 ? pub : undefined,
        privateSubnetIds: priv,
        isolatedSubnetIds: iso.length > 0 ? iso : undefined,
      });
      this.hasIsolatedSubnets = iso.length > 0;
      // Skip creating VPC endpoints on an imported VPC — they may already
      // exist, and attempting to add them can collide on naming or fail
      // the import. Operators can add endpoints manually if needed.
      new cdk.CfnOutput(this, 'VpcId', { value: this.vpc.vpcId, exportName: `a2tw-${cfg.envName}-VpcId` });
      new cdk.CfnOutput(this, 'VpcImportMode', { value: 'imported' });
      return;
    }

    // --- Create a new VPC ---
    const vpc = new ec2.Vpc(this, 'Vpc', {
      vpcName: `a2tw-${cfg.envName}`,
      ipAddresses: ec2.IpAddresses.cidr(cfg.vpc.cidr),
      maxAzs: cfg.vpc.maxAzs,
      natGateways: cfg.vpc.natGateways,
      subnetConfiguration: [
        { name: 'public', subnetType: ec2.SubnetType.PUBLIC, cidrMask: 24 },
        { name: 'private', subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS, cidrMask: 22 },
        { name: 'isolated', subnetType: ec2.SubnetType.PRIVATE_ISOLATED, cidrMask: 24 },
      ],
    });
    this.vpc = vpc;
    this.hasIsolatedSubnets = true;

    // Gateway endpoints (free)
    vpc.addGatewayEndpoint('S3Gateway', { service: ec2.GatewayVpcEndpointAwsService.S3 });
    vpc.addGatewayEndpoint('DynamoGateway', { service: ec2.GatewayVpcEndpointAwsService.DYNAMODB });

    // Interface endpoints (paid per-AZ, but cheaper than NAT for heavy AWS-API traffic)
    const interfaceServices: [string, ec2.InterfaceVpcEndpointAwsService][] = [
      ['Secrets', ec2.InterfaceVpcEndpointAwsService.SECRETS_MANAGER],
      ['Sns', ec2.InterfaceVpcEndpointAwsService.SNS],
      ['Sqs', ec2.InterfaceVpcEndpointAwsService.SQS],
      ['Events', ec2.InterfaceVpcEndpointAwsService.EVENTBRIDGE],
      ['EcrApi', ec2.InterfaceVpcEndpointAwsService.ECR],
      ['EcrDocker', ec2.InterfaceVpcEndpointAwsService.ECR_DOCKER],
      ['Logs', ec2.InterfaceVpcEndpointAwsService.CLOUDWATCH_LOGS],
    ];
    for (const [name, svc] of interfaceServices) {
      vpc.addInterfaceEndpoint(`${name}Endpoint`, {
        service: svc,
        privateDnsEnabled: true,
      });
    }

    new cdk.CfnOutput(this, 'VpcId', { value: vpc.vpcId, exportName: `a2tw-${cfg.envName}-VpcId` });
  }
}
