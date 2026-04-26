import * as cdk from 'aws-cdk-lib';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as kms from 'aws-cdk-lib/aws-kms';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';

export interface StorageStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
  kmsKey: kms.IKey;
}

export class StorageStack extends cdk.Stack {
  public readonly sourceBucket: s3.Bucket;
  public readonly artifactsBucket: s3.Bucket;
  public readonly dataBucket: s3.Bucket;

  constructor(scope: Construct, id: string, props: StorageStackProps) {
    super(scope, id, props);
    const { cfg, kmsKey } = props;

    const accountId = cdk.Stack.of(this).account;
    const removal = cfg.envName === 'prod' ? cdk.RemovalPolicy.RETAIN : cdk.RemovalPolicy.DESTROY;

    // CodeBuild source bucket (latest.zip + migrations/*.sql)
    this.sourceBucket = new s3.Bucket(this, 'SourceBucket', {
      bucketName: `a2tw-${cfg.envName}-source-${accountId}`,
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      versioned: true,
      lifecycleRules: [{
        id: 'expire-old-versions',
        noncurrentVersionExpiration: cdk.Duration.days(30),
      }],
      removalPolicy: removal,
      autoDeleteObjects: removal === cdk.RemovalPolicy.DESTROY,
    });

    // Agent deployment artifacts (agent code bundles uploaded by deployment service)
    this.artifactsBucket = new s3.Bucket(this, 'ArtifactsBucket', {
      bucketName: `a2tw-${cfg.envName}-artifacts-${accountId}`,
      encryption: s3.BucketEncryption.KMS,
      encryptionKey: kmsKey,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      versioned: true,
      removalPolicy: removal,
      autoDeleteObjects: removal === cdk.RemovalPolicy.DESTROY,
    });

    // Data bucket (workspace data, KB documents, exports)
    this.dataBucket = new s3.Bucket(this, 'DataBucket', {
      bucketName: `a2tw-${cfg.envName}-data-${accountId}`,
      encryption: s3.BucketEncryption.KMS,
      encryptionKey: kmsKey,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      removalPolicy: removal,
      autoDeleteObjects: removal === cdk.RemovalPolicy.DESTROY,
    });

    new cdk.CfnOutput(this, 'SourceBucketName', { value: this.sourceBucket.bucketName });
    new cdk.CfnOutput(this, 'ArtifactsBucketName', { value: this.artifactsBucket.bucketName });
    new cdk.CfnOutput(this, 'DataBucketName', { value: this.dataBucket.bucketName });
  }
}
