import * as cdk from 'aws-cdk-lib';
import * as codebuild from 'aws-cdk-lib/aws-codebuild';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';

export interface CodeBuildStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
  sourceBucket: s3.IBucket;
  ecrRepos: Record<string, ecr.IRepository>;
}

export class CodeBuildStack extends cdk.Stack {
  public readonly project: codebuild.Project;

  constructor(scope: Construct, id: string, props: CodeBuildStackProps) {
    super(scope, id, props);
    const { cfg, sourceBucket, ecrRepos } = props;

    // The existing buildspec.yml at the repo root handles multi-service builds.
    // CodeBuild pulls source from S3 (repo root = zip root).
    this.project = new codebuild.Project(this, 'BuildProject', {
      projectName: 'a2tw-service-build',
      source: codebuild.Source.s3({
        bucket: sourceBucket,
        path: 'source/latest.zip',
      }),
      buildSpec: codebuild.BuildSpec.fromSourceFilename('buildspec.yml'),
      environment: {
        buildImage: codebuild.LinuxBuildImage.STANDARD_7_0,
        computeType: codebuild.ComputeType.MEDIUM,
        privileged: true, // required for docker build
        environmentVariables: {
          AWS_ACCOUNT_ID: { value: cdk.Stack.of(this).account },
          AWS_DEFAULT_REGION: { value: cfg.region },
          ENV_NAME: { value: cfg.envName },
          IMAGE_TAG: { value: 'latest' },
        },
      },
      timeout: cdk.Duration.minutes(60),
      cache: codebuild.Cache.local(codebuild.LocalCacheMode.DOCKER_LAYER, codebuild.LocalCacheMode.SOURCE),
    });

    // ECR push permissions (all 8 repos)
    for (const repo of Object.values(ecrRepos)) {
      repo.grantPullPush(this.project.grantPrincipal);
    }
    this.project.addToRolePolicy(new iam.PolicyStatement({
      actions: ['ecr:GetAuthorizationToken'],
      resources: ['*'],
    }));

    sourceBucket.grantRead(this.project);

    new cdk.CfnOutput(this, 'CodeBuildProjectName', { value: this.project.projectName });
  }
}
