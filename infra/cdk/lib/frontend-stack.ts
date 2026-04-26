import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as elbv2 from 'aws-cdk-lib/aws-elasticloadbalancingv2';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as cloudfront from 'aws-cdk-lib/aws-cloudfront';
import * as origins from 'aws-cdk-lib/aws-cloudfront-origins';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';

function mapPriceClass(p: string): cloudfront.PriceClass {
  switch (p) {
    case 'PriceClass_100': return cloudfront.PriceClass.PRICE_CLASS_100;
    case 'PriceClass_200': return cloudfront.PriceClass.PRICE_CLASS_200;
    case 'PriceClass_All': return cloudfront.PriceClass.PRICE_CLASS_ALL;
    default: return cloudfront.PriceClass.PRICE_CLASS_100;
  }
}

// AWS-managed prefix list of CloudFront origin-facing IPs.
const CLOUDFRONT_ORIGIN_FACING_PREFIX_LIST: Record<string, string> = {
  'us-east-1': 'pl-3b927c52',
  'us-east-2': 'pl-b6a144df',
  'us-west-1': 'pl-4ea04527',
  'us-west-2': 'pl-82a045eb',
  'eu-west-1': 'pl-4fa04526',
  'eu-central-1': 'pl-a3a144ca',
  'ap-northeast-1': 'pl-58a04531',
  'ap-southeast-1': 'pl-31a34658',
  'ap-southeast-2': 'pl-b8a742d1',
};

export interface FrontendStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
  alb: elbv2.IApplicationLoadBalancer;
  albSecurityGroup: ec2.ISecurityGroup;
}

/**
 * Frontend = S3 + CloudFront for the user-portal SPA.
 *
 * Layout:
 *   - ALB is INTERNAL (no public IP); CloudFront reaches it via VPC Origin.
 *     ALB SG only accepts CloudFront origin-facing prefix list on :80.
 *   - Viewer-request CF Function rewrites SPA deep-link paths to /index.html.
 *     This replaces the old distribution-level `errorResponses` 404 -> /index.html
 *     mapping, which also swallowed ALB 404/403 responses and returned the SPA
 *     HTML instead of the real API error.
 *
 * Caching:
 *   - Hashed JS/CSS: long-lived.
 *   - index.html: no-cache.
 *   - /api/*, /auth/*, /health: forwarded to ALB, no caching.
 *
 * Local dev: set VITE_API_BASE_URL to the CloudFront HTTPS domain. The ALB
 * is private; laptops cannot reach it directly, which is the point.
 */
export class FrontendStack extends cdk.Stack {
  public readonly bucket: s3.Bucket;
  public readonly distribution: cloudfront.Distribution;

  constructor(scope: Construct, id: string, props: FrontendStackProps) {
    super(scope, id, props);
    const { cfg, alb, albSecurityGroup } = props;
    const accountId = cdk.Stack.of(this).account;
    const removal = cfg.envName === 'prod' ? cdk.RemovalPolicy.RETAIN : cdk.RemovalPolicy.DESTROY;

    this.bucket = new s3.Bucket(this, 'FrontendBucket', {
      bucketName: `a2tw-${cfg.envName}-frontend-${accountId}`,
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      removalPolicy: removal,
      autoDeleteObjects: removal === cdk.RemovalPolicy.DESTROY,
    });

    // Restrict ALB ingress to the CloudFront origin-facing prefix list only.
    const prefixListId = CLOUDFRONT_ORIGIN_FACING_PREFIX_LIST[cfg.region];
    if (!prefixListId) {
      throw new Error(`No CloudFront origin-facing prefix list ID configured for region ${cfg.region}`);
    }
    new ec2.CfnSecurityGroupIngress(this, 'AlbIngressFromCloudFront', {
      groupId: albSecurityGroup.securityGroupId,
      ipProtocol: 'tcp',
      fromPort: 80,
      toPort: 80,
      sourcePrefixListId: prefixListId,
      description: 'CloudFront VPC Origin to internal ALB (origin-facing prefix list)',
    });

    const apiOrigin = origins.VpcOrigin.withApplicationLoadBalancer(alb, {
      httpPort: 80,
      protocolPolicy: cloudfront.OriginProtocolPolicy.HTTP_ONLY,
      readTimeout: cdk.Duration.seconds(60),
      keepaliveTimeout: cdk.Duration.seconds(60),
    });

    const apiBehavior: cloudfront.BehaviorOptions = {
      origin: apiOrigin,
      allowedMethods: cloudfront.AllowedMethods.ALLOW_ALL,
      cachePolicy: cloudfront.CachePolicy.CACHING_DISABLED,
      originRequestPolicy: cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
      responseHeadersPolicy: this.buildCorsPolicy(cfg),
      viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
      compress: true,
    };

    // Viewer-request CloudFront Function: rewrite any path that isn't an
    // API, static asset, or the root to /index.html, so the SPA router
    // handles deep links without relying on distribution-level errorResponses.
    const spaRewriteFn = new cloudfront.Function(this, 'SpaRewriteFn', {
      functionName: `a2tw-${cfg.envName}-spa-rewrite`,
      comment: 'Rewrite SPA deep-link paths to /index.html',
      runtime: cloudfront.FunctionRuntime.JS_2_0,
      code: cloudfront.FunctionCode.fromInline(`
function handler(event) {
  var req = event.request;
  var uri = req.uri;
  // Leave API and health paths alone (they route to the ALB via their own behaviors).
  if (uri.startsWith('/api/') || uri.startsWith('/auth/') || uri === '/health' || uri === '/healthz') {
    return req;
  }
  // Hashed assets: path has a dot in the last segment -> serve as-is.
  var last = uri.substring(uri.lastIndexOf('/') + 1);
  if (last.indexOf('.') !== -1) {
    return req;
  }
  // Everything else is a SPA route -> rewrite to /index.html.
  req.uri = '/index.html';
  return req;
}
      `.trim()),
    });

    const spaBehavior: cloudfront.BehaviorOptions = {
      origin: origins.S3BucketOrigin.withOriginAccessControl(this.bucket),
      viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
      cachePolicy: cloudfront.CachePolicy.CACHING_OPTIMIZED,
      compress: true,
      functionAssociations: [{
        function: spaRewriteFn,
        eventType: cloudfront.FunctionEventType.VIEWER_REQUEST,
      }],
    };

    this.distribution = new cloudfront.Distribution(this, 'Distribution', {
      comment: `A2TW ${cfg.envName} - user portal + API proxy (internal ALB via VPC Origin)`,
      priceClass: mapPriceClass(cfg.frontend.priceClass),
      defaultRootObject: 'index.html',
      defaultBehavior: spaBehavior,
      additionalBehaviors: {
        '/api/*': apiBehavior,
        '/auth/*': apiBehavior,
        '/health': apiBehavior,
        '/healthz': apiBehavior,
        '/index.html': {
          origin: origins.S3BucketOrigin.withOriginAccessControl(this.bucket),
          viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
          cachePolicy: cloudfront.CachePolicy.CACHING_DISABLED,
        },
      },
      // No distribution-level errorResponses — SPA routing is handled by the
      // viewer-request function instead, so ALB 403/404 responses pass through.
    });

    new cdk.CfnOutput(this, 'CloudFrontDomain', { value: this.distribution.distributionDomainName });
    new cdk.CfnOutput(this, 'CloudFrontId', { value: this.distribution.distributionId });
    new cdk.CfnOutput(this, 'FrontendBucketName', { value: this.bucket.bucketName });
    new cdk.CfnOutput(this, 'FrontendInstructions', {
      value: [
        `Deploy SPA: scripts/deploy/06-deploy-frontend.sh ${cfg.envName}`,
        `Local dev: set VITE_API_BASE_URL=https://${this.distribution.distributionDomainName} (ALB is private)`,
      ].join(' | '),
    });
  }

  private buildCorsPolicy(cfg: EnvConfig): cloudfront.IResponseHeadersPolicy {
    const allowedOrigins: string[] = [];
    if (cfg.frontend.allowLocalDevOrigin) {
      allowedOrigins.push(cfg.frontend.localDevOrigin);
    }
    if (allowedOrigins.length === 0) {
      return cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS;
    }

    return new cloudfront.ResponseHeadersPolicy(this, 'ApiCorsPolicy', {
      responseHeadersPolicyName: `a2tw-${cfg.envName}-api-cors`,
      corsBehavior: {
        accessControlAllowCredentials: true,
        accessControlAllowHeaders: [
          'Content-Type',
          'Authorization',
          'X-Dev-User-Id',
          'X-Requested-With',
          'Accept',
        ],
        accessControlAllowMethods: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
        accessControlAllowOrigins: allowedOrigins,
        accessControlExposeHeaders: ['Content-Type', 'Content-Length'],
        accessControlMaxAge: cdk.Duration.minutes(10),
        originOverride: true,
      },
    });
  }
}
