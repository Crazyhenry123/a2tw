import * as cdk from 'aws-cdk-lib';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as kms from 'aws-cdk-lib/aws-kms';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';

export interface SecurityStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
}

export class SecurityStack extends cdk.Stack {
  public readonly kmsKey: kms.Key;
  public readonly ecsTaskRole: iam.Role;
  public readonly agentcoreRole: iam.Role;

  constructor(scope: Construct, id: string, props: SecurityStackProps) {
    super(scope, id, props);
    const { cfg } = props;

    this.kmsKey = new kms.Key(this, 'MainKey', {
      alias: `alias/a2tw-${cfg.envName}`,
      description: `A2TW ${cfg.envName} KMS key (S3, Secrets Manager, Logs)`,
      enableKeyRotation: true,
      removalPolicy: cfg.envName === 'prod' ? cdk.RemovalPolicy.RETAIN : cdk.RemovalPolicy.DESTROY,
    });

    // ECS task role: what the application code can do (Bedrock, S3, DynamoDB, Secrets)
    this.ecsTaskRole = new iam.Role(this, 'EcsTaskRole', {
      roleName: `a2tw-${cfg.envName}-ecs-task`,
      assumedBy: new iam.ServicePrincipal('ecs-tasks.amazonaws.com'),
      description: 'Application runtime role for A2TW services',
    });
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'bedrock:InvokeModel',
        'bedrock:InvokeModelWithResponseStream',
        'bedrock:GetFoundationModel',
        'bedrock:ListFoundationModels',
        'bedrock:GetInferenceProfile',
        'bedrock:ListInferenceProfiles',
        'bedrock:ApplyGuardrail',
        'bedrock:GetGuardrail',
        'bedrock:ListGuardrails',
        'bedrock:CreateGuardrail',
        'bedrock:UpdateGuardrail',
        'bedrock:DeleteGuardrail',
      ],
      resources: ['*'],
    }));
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'bedrock-agentcore:*',
        'bedrock-agentcore-control:*',
      ],
      resources: ['*'],
    }));
    // bedrock-agent APIs drive the dept-admin KB builder (CreateKnowledgeBase,
    // StartIngestionJob, etc.). Kept separate from the main bedrock policy so
    // scope is obvious.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'bedrock-agent:CreateKnowledgeBase',
        'bedrock-agent:GetKnowledgeBase',
        'bedrock-agent:DeleteKnowledgeBase',
        'bedrock-agent:CreateDataSource',
        'bedrock-agent:GetDataSource',
        'bedrock-agent:DeleteDataSource',
        'bedrock-agent:StartIngestionJob',
        'bedrock-agent:GetIngestionJob',
        'bedrock:Retrieve',
      ],
      resources: ['*'],
    }));
    // Deployment service calls CreateAgentRuntime / CreateGateway, which
    // attach an AgentCore role. iam:PassRole is required and must permit
    // the `bedrock-agentcore` service (not just plain `bedrock`).
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['iam:PassRole'],
      resources: [
        `arn:aws:iam::${cdk.Stack.of(this).account}:role/a2tw-${cfg.envName}-*`,
      ],
      conditions: {
        StringEquals: {
          'iam:PassedToService': [
            'bedrock.amazonaws.com',
            'bedrock-agent.amazonaws.com',
            'bedrock-agentcore.amazonaws.com',
          ],
        },
      },
    }));
    // Credential service validates BYO runtime role ARNs via GetRole
    // (checks the assume-role policy admits bedrock-agentcore). Scoped to
    // the a2tw-<env>-* name pattern so we can't enumerate arbitrary roles.
    // CreateRole / PutRolePolicy / DeleteRole are needed for the
    // scoped-template flow which creates workspace-isolated runtime roles.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'iam:GetRole',
        'iam:CreateRole',
        'iam:DeleteRole',
        'iam:PutRolePolicy',
        'iam:DeleteRolePolicy',
        'iam:TagRole',
        'iam:UntagRole',
      ],
      resources: [
        `arn:aws:iam::${cdk.Stack.of(this).account}:role/a2tw-${cfg.envName}-*`,
      ],
    }));
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['secretsmanager:GetSecretValue', 'secretsmanager:DescribeSecret'],
      resources: [`arn:aws:secretsmanager:${cfg.region}:${cdk.Stack.of(this).account}:secret:a2tw/${cfg.envName}/*`],
    }));
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['kms:Decrypt', 'kms:DescribeKey', 'kms:GenerateDataKey'],
      resources: [this.kmsKey.keyArn],
    }));
    // DynamoDB tables + S3 buckets scoped by naming convention — avoids a
    // cross-stack cycle with Database/Storage stacks.
    const accountId = cdk.Stack.of(this).account;
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'dynamodb:GetItem', 'dynamodb:PutItem', 'dynamodb:UpdateItem', 'dynamodb:DeleteItem',
        'dynamodb:Query', 'dynamodb:Scan', 'dynamodb:BatchGetItem', 'dynamodb:BatchWriteItem',
        'dynamodb:DescribeTable',
      ],
      resources: [
        `arn:aws:dynamodb:${cfg.region}:${accountId}:table/a2tw-${cfg.envName}-*`,
        `arn:aws:dynamodb:${cfg.region}:${accountId}:table/a2tw-${cfg.envName}-*/index/*`,
      ],
    }));
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        's3:GetObject', 's3:PutObject', 's3:DeleteObject', 's3:ListBucket',
        's3:GetBucketLocation', 's3:AbortMultipartUpload',
      ],
      resources: [
        `arn:aws:s3:::a2tw-${cfg.envName}-artifacts-${accountId}`,
        `arn:aws:s3:::a2tw-${cfg.envName}-artifacts-${accountId}/*`,
        `arn:aws:s3:::a2tw-${cfg.envName}-data-${accountId}`,
        `arn:aws:s3:::a2tw-${cfg.envName}-data-${accountId}/*`,
        // Migration task reads SQL files from the source bucket
        `arn:aws:s3:::a2tw-${cfg.envName}-source-${accountId}`,
        `arn:aws:s3:::a2tw-${cfg.envName}-source-${accountId}/*`,
      ],
    }));
    // Resource scanning (credential service enumerates these in customer accounts,
    // but we also read our own account during development)
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        's3:ListAllMyBuckets',
        's3:GetBucketLocation',
        'lambda:ListFunctions',
        'ec2:DescribeInstances',
        'rds:DescribeDBInstances',
        'rds:DescribeDBClusters',
        'dynamodb:ListTables',
        'ecs:ListClusters',
        'ecs:ListServices',
        'es:ListDomainNames',
        'aoss:ListCollections',
        'sts:GetCallerIdentity',
      ],
      resources: ['*'],
    }));
    // Cross-account role assumption (credential service assumes customer-provided roles)
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['sts:AssumeRole'],
      resources: ['*'],
    }));

    // Dept-admin workstation (Phase 2 — Bedrock KB build). Scoped to the
    // bedrock-agent control plane for Knowledge Base lifecycle + Kendra
    // describe (read-only) + Retrieve.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'bedrock-agent:CreateKnowledgeBase',
        'bedrock-agent:GetKnowledgeBase',
        'bedrock-agent:DeleteKnowledgeBase',
        'bedrock-agent:CreateDataSource',
        'bedrock-agent:GetDataSource',
        'bedrock-agent:DeleteDataSource',
        'bedrock-agent:StartIngestionJob',
        'bedrock-agent:GetIngestionJob',
        'bedrock:Retrieve',
        'kendra:DescribeIndex',
        'kendra:Retrieve',
      ],
      resources: ['*'],
    }));
    // Bedrock must PassRole to the dept-KB role the admin supplies. We can't
    // know the role ARN at deploy time; the app layer validates the role's
    // account against A2TW_ORG_AWS_ACCOUNT_IDS before calling Bedrock.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['iam:PassRole'],
      resources: [`arn:aws:iam::${accountId}:role/a2tw-*`],
      conditions: {
        StringEquals: {
          'iam:PassedToService': ['bedrock.amazonaws.com', 'bedrock-agent.amazonaws.com'],
        },
      },
    }));

    // Dept-admin workstation (Phase 4 — CodeBuild-backed tool Lambda).
    // Deployment service triggers builds and polls their state.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'codebuild:StartBuild',
        'codebuild:BatchGetBuilds',
        'codebuild:StopBuild',
      ],
      resources: [
        `arn:aws:codebuild:${cfg.region}:${accountId}:project/a2tw-tool-lambda-build`,
      ],
    }));
    // Deployment service reads function_arn.txt back from the build output.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:GetObject'],
      resources: [
        `arn:aws:s3:::a2tw-${cfg.envName}-source-${accountId}/tool-builds/*`,
      ],
    }));
    // Per-deploy agent-runtime CodeBuild (Phase 5 — proposal-to-deploy cycle).
    // Deployment service triggers arm64 bundle builds and polls their state,
    // then reads the packaged src.zip back from artifacts bucket.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['codebuild:StartBuild', 'codebuild:BatchGetBuilds'],
      resources: [
        `arn:aws:codebuild:${cfg.region}:${accountId}:project/a2tw-${cfg.envName}-agent-runtime-build`,
      ],
    }));
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      // DeleteObject is here (deviation from the initial plan) so the
      // Task 10 DELETE /deployments/{id} endpoint can clean up old bundles.
      actions: ['s3:GetObject', 's3:PutObject', 's3:DeleteObject', 's3:ListBucket'],
      resources: [
        `arn:aws:s3:::a2tw-${cfg.envName}-artifacts-${accountId}`,
        `arn:aws:s3:::a2tw-${cfg.envName}-artifacts-${accountId}/packages/*`,
        `arn:aws:s3:::a2tw-${cfg.envName}-artifacts-${accountId}/runtime-bundles/*`,
      ],
    }));
    // Playground (Phase 5 — next) needs to invoke the deployed Lambda +
    // tail logs. Scoped to our naming convention so a compromised service
    // can't touch anything else.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['lambda:InvokeFunction', 'lambda:GetFunction'],
      resources: [
        `arn:aws:lambda:${cfg.region}:${accountId}:function:a2tw-dept-tool-*`,
      ],
    }));
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['logs:GetLogEvents', 'logs:FilterLogEvents', 'logs:DescribeLogStreams'],
      resources: [
        `arn:aws:logs:${cfg.region}:${accountId}:log-group:/aws/lambda/a2tw-dept-tool-*:*`,
      ],
    }));
    // Monitoring tab: observability service reads CloudWatch metrics for the
    // AgentCore namespaces and tails runtime-session log groups.
    //
    // NOTE on scoping: the initial version of this policy used a
    // `cloudwatch:namespace` condition key to scope reads to just the
    // AgentCore namespaces. That condition key is ONLY enforced by
    // `cloudwatch:PutMetricData` per AWS's Service Authorization Reference —
    // the read APIs (GetMetricStatistics, GetMetricData, ListMetrics) do not
    // support resource- or condition-level scoping, so the only options are
    // deny-all or allow-read-all on `*`. Every request in dev returned
    // AccessDenied until the condition was removed 2026-04-25. Blast radius
    // is bounded: read-only metric data, no customer data.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'cloudwatch:GetMetricStatistics',
        'cloudwatch:GetMetricData',
        'cloudwatch:ListMetrics',
      ],
      resources: ['*'],
    }));
    // Reading AgentCore runtime logs: the real log-group path is
    // /aws/bedrock-agentcore/runtimes/<name>-<suffix>-DEFAULT (plural
    // "runtimes", not "runtime-logs" that the initial policy assumed).
    // describe_log_groups also doesn't accept an ARN resource scope —
    // it must be on `*` — so that call is granted in its own statement.
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'logs:FilterLogEvents',
        'logs:GetLogEvents',
        'logs:DescribeLogStreams',
      ],
      resources: [
        `arn:aws:logs:${cfg.region}:${accountId}:log-group:/aws/bedrock-agentcore/runtimes/*`,
        `arn:aws:logs:${cfg.region}:${accountId}:log-group:/aws/bedrock-agentcore/runtimes/*:log-stream:*`,
      ],
    }));
    this.ecsTaskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['logs:DescribeLogGroups'],
      resources: ['*'],
    }));

    // ECS execution role is created locally inside the ECS stack. Defining it
    // here would force a cross-stack grant for log groups (the log driver
    // auto-grants) which creates a dependency cycle.

    // AgentCore default runtime role: shared across all workspace deployments,
    // scoped per-workspace via session tags. Deployment service calls
    // CreateAgentRuntime with session tags workspace_id=<id> + deployment_id=<id>,
    // and every policy below gates data access on
    // aws:PrincipalTag/workspace_id so a runtime can only reach its own
    // workspace's data.
    const accountIdForRole = cdk.Stack.of(this).account;
    this.agentcoreRole = new iam.Role(this, 'AgentCoreRole', {
      roleName: `a2tw-${cfg.envName}-agentcore`,
      // `sts:TagSession` lets the deployment service attach session tags when
      // the service assumes this role — without it, PrincipalTag conditions
      // below never match and every data action is denied.
      assumedBy: new iam.CompositePrincipal(
        new iam.ServicePrincipal('bedrock-agentcore.amazonaws.com'),
      ),
      description: 'Runtime role assumed by AgentCore-deployed agents; workspace-scoped via session tags',
    });
    this.agentcoreRole.assumeRolePolicy?.addStatements(new iam.PolicyStatement({
      actions: ['sts:TagSession'],
      principals: [new iam.ServicePrincipal('bedrock-agentcore.amazonaws.com')],
    }));

    // Workspace-neutral: model invocation, guardrail apply, AgentCore plane.
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'bedrock:InvokeModel',
        'bedrock:InvokeModelWithResponseStream',
        'bedrock:ApplyGuardrail',
        'bedrock:GetGuardrail',
        'bedrock-agentcore:*',
      ],
      resources: ['*'],
    }));
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: ['logs:CreateLogGroup', 'logs:CreateLogStream', 'logs:PutLogEvents'],
      resources: [`arn:aws:logs:${cfg.region}:${accountIdForRole}:log-group:/aws/bedrock-agentcore/*`],
    }));

    // Workspace-scoped S3 — data bucket under workspaces/<id>/ prefix.
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:GetObject', 's3:PutObject', 's3:DeleteObject', 's3:AbortMultipartUpload'],
      resources: [
        // Templating: S3 object-key conditions use ${aws:PrincipalTag/...}
        // inside Resource is *only* valid when we split into condition form.
        // Using a condition instead of interpolating into ARN keeps the
        // policy stable across CDK/CFN escaping.
        `arn:aws:s3:::a2tw-${cfg.envName}-data-${accountIdForRole}/*`,
      ],
      conditions: {
        StringLike: {
          's3:prefix': ['workspaces/${aws:PrincipalTag/workspace_id}/*'],
        },
        StringEquals: {
          // redundant but cheap: forces a non-empty tag
          'aws:PrincipalTag/workspace_id': '${aws:PrincipalTag/workspace_id}',
        },
      },
    }));
    // ListBucket on the same prefix so the agent can iterate its own files
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:ListBucket'],
      resources: [`arn:aws:s3:::a2tw-${cfg.envName}-data-${accountIdForRole}`],
      conditions: {
        StringLike: {
          's3:prefix': ['workspaces/${aws:PrincipalTag/workspace_id}/*'],
        },
      },
    }));
    // Read-only on the artifacts bucket (model bundles, packaged agents) —
    // these are shared platform artifacts, not workspace data, but we still
    // require a workspace tag so untagged callers can't reach them.
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:GetObject'],
      resources: [`arn:aws:s3:::a2tw-${cfg.envName}-artifacts-${accountIdForRole}/*`],
      conditions: {
        StringLike: { 'aws:PrincipalTag/workspace_id': '*' },
      },
    }));

    // Workspace-scoped DynamoDB — session/memory tables named a2tw-<env>-ws-<id>-*
    // use the workspace_id tag as the leading key pattern.
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'dynamodb:GetItem', 'dynamodb:PutItem', 'dynamodb:UpdateItem', 'dynamodb:DeleteItem',
        'dynamodb:Query', 'dynamodb:BatchGetItem', 'dynamodb:BatchWriteItem',
      ],
      resources: [
        `arn:aws:dynamodb:${cfg.region}:${accountIdForRole}:table/a2tw-${cfg.envName}-agent-memory`,
        `arn:aws:dynamodb:${cfg.region}:${accountIdForRole}:table/a2tw-${cfg.envName}-agent-memory/index/*`,
      ],
      conditions: {
        'ForAllValues:StringEquals': {
          'dynamodb:LeadingKeys': ['${aws:PrincipalTag/workspace_id}'],
        },
      },
    }));

    // Bedrock Knowledge Base retrieval — scoped by KB resource tag
    // `workspace_id` that matches the runtime's session tag. Knowledge bases
    // the Dept Admin workstation provisions automatically get this tag.
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: ['bedrock:Retrieve', 'bedrock:RetrieveAndGenerate'],
      resources: [`arn:aws:bedrock:${cfg.region}:${accountIdForRole}:knowledge-base/*`],
      conditions: {
        StringEquals: {
          'aws:ResourceTag/workspace_id': '${aws:PrincipalTag/workspace_id}',
        },
      },
    }));
    // List-style calls on KBs don't support resource tag conditions in the
    // same way — gate on presence of the workspace_id session tag only.
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: ['bedrock:ListKnowledgeBases'],
      resources: ['*'],
      conditions: {
        StringLike: { 'aws:PrincipalTag/workspace_id': '*' },
      },
    }));

    // Workspace-scoped secrets: a2tw/<env>/ws/<workspace_id>/*
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: ['secretsmanager:GetSecretValue', 'secretsmanager:DescribeSecret'],
      resources: [
        `arn:aws:secretsmanager:${cfg.region}:${accountIdForRole}:secret:a2tw/${cfg.envName}/ws/*`,
      ],
      conditions: {
        StringLike: {
          'secretsmanager:SecretId': [
            `arn:aws:secretsmanager:${cfg.region}:${accountIdForRole}:secret:a2tw/${cfg.envName}/ws/\${aws:PrincipalTag/workspace_id}/*`,
          ],
        },
      },
    }));

    // KMS for decrypting workspace data (same key protects S3/DynamoDB/secrets).
    this.agentcoreRole.addToPolicy(new iam.PolicyStatement({
      actions: ['kms:Decrypt', 'kms:GenerateDataKey', 'kms:DescribeKey'],
      resources: [this.kmsKey.keyArn],
      conditions: {
        StringLike: { 'aws:PrincipalTag/workspace_id': '*' },
      },
    }));

    new cdk.CfnOutput(this, 'KmsKeyArn', { value: this.kmsKey.keyArn });
    new cdk.CfnOutput(this, 'EcsTaskRoleArn', { value: this.ecsTaskRole.roleArn });
    new cdk.CfnOutput(this, 'AgentCoreRoleArn', { value: this.agentcoreRole.roleArn });
  }
}
