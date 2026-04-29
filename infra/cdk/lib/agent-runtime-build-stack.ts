// infra/cdk/lib/agent-runtime-build-stack.ts
import * as cdk from 'aws-cdk-lib';
import * as codebuild from 'aws-cdk-lib/aws-codebuild';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as s3 from 'aws-cdk-lib/aws-s3';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';

export interface AgentRuntimeBuildStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
  // Artifacts bucket hosts both the CodeBuild source (packages/*) and
  // the built bundles (runtime-bundles/*).
  artifactsBucket: s3.IBucket;
}

export class AgentRuntimeBuildStack extends cdk.Stack {
  public readonly project: codebuild.Project;

  constructor(scope: Construct, id: string, props: AgentRuntimeBuildStackProps) {
    super(scope, id, props);
    const { cfg, artifactsBucket } = props;

    // Separate project from the service-build project (infra/cdk/lib/codebuild-stack.ts)
    // because this one is per-deployment, arm64, and produces a code zip rather
    // than a docker image.
    this.project = new codebuild.Project(this, 'AgentRuntimeBuildProject', {
      projectName: `a2tw-${cfg.envName}-agent-runtime-build`,
      // Per-build source is supplied via sourceLocationOverride; declare a
      // placeholder so CDK accepts the config.
      source: codebuild.Source.s3({
        bucket: artifactsBucket,
        path: 'packages/_bootstrap/src.zip',
      }),
      buildSpec: codebuild.BuildSpec.fromSourceFilename('buildspec.yml'),
      environment: {
        // ARM64 image — AgentCore requires arm64 wheels.
        buildImage: codebuild.LinuxArmBuildImage.AMAZON_LINUX_2_STANDARD_3_0,
        computeType: codebuild.ComputeType.SMALL,
        privileged: false,
      },
      // Overridden per-build; declare placeholder to satisfy CDK.
      artifacts: codebuild.Artifacts.s3({
        bucket: artifactsBucket,
        path: 'runtime-bundles',
        includeBuildId: false,
        packageZip: true,
      }),
      timeout: cdk.Duration.minutes(10),
      queuedTimeout: cdk.Duration.minutes(5),
    });

    artifactsBucket.grantRead(this.project, 'packages/*');
    artifactsBucket.grantWrite(this.project, 'runtime-bundles/*');

    new cdk.CfnOutput(this, 'AgentRuntimeBuildProjectName', {
      value: this.project.projectName,
    });
  }
}
