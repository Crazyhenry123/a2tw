import * as cdk from 'aws-cdk-lib';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';
import { SERVICES } from '../config/services';

export interface EcrStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
}

export class EcrStack extends cdk.Stack {
  public readonly repos: Record<string, ecr.Repository>;

  constructor(scope: Construct, id: string, props: EcrStackProps) {
    super(scope, id, props);
    const { cfg } = props;
    this.repos = {};

    const removal = cfg.envName === 'prod' ? cdk.RemovalPolicy.RETAIN : cdk.RemovalPolicy.DESTROY;

    for (const svc of SERVICES) {
      const repo = new ecr.Repository(this, `Repo-${svc.name}`, {
        repositoryName: `a2tw/${svc.name}`,
        imageScanOnPush: true,
        encryption: ecr.RepositoryEncryption.AES_256,
        removalPolicy: removal,
        emptyOnDelete: removal === cdk.RemovalPolicy.DESTROY,
        lifecycleRules: [
          {
            description: 'Keep last 10 tagged images',
            tagStatus: ecr.TagStatus.TAGGED,
            tagPrefixList: [cfg.envName],
            maxImageCount: 10,
          },
          {
            description: 'Expire untagged after 7 days',
            tagStatus: ecr.TagStatus.UNTAGGED,
            maxImageAge: cdk.Duration.days(7),
          },
        ],
      });
      this.repos[svc.name] = repo;
    }

    new cdk.CfnOutput(this, 'EcrRegistry', {
      value: `${cdk.Stack.of(this).account}.dkr.ecr.${cfg.region}.amazonaws.com`,
    });
  }
}
