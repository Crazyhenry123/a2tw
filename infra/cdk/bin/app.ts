#!/usr/bin/env node
import 'source-map-support/register';
import * as cdk from 'aws-cdk-lib';
import { loadConfig } from '../config';
import { NetworkingStack } from '../lib/networking-stack';
import { SecurityStack } from '../lib/security-stack';
import { StorageStack } from '../lib/storage-stack';
import { EcrStack } from '../lib/ecr-stack';
import { DatabaseStack } from '../lib/database-stack';
import { CodeBuildStack } from '../lib/codebuild-stack';
import { AgentRuntimeBuildStack } from '../lib/agent-runtime-build-stack';
import { EcsStack } from '../lib/ecs-stack';
import { FrontendStack } from '../lib/frontend-stack';
import { MonitoringStack } from '../lib/monitoring-stack';

const app = new cdk.App();

// Select environment via: cdk deploy -c envName=dev  (defaults to dev)
const envName = (app.node.tryGetContext('envName') as string) || 'dev';
const cfg = loadConfig(envName);

const env: cdk.Environment = {
  account: cfg.account,
  region: cfg.region,
};

const prefix = `A2TW-${cfg.envName}`;
const tags = { Project: 'agent2theworld', Environment: cfg.envName, ManagedBy: 'cdk' };

const networking = new NetworkingStack(app, `${prefix}-Networking`, { env, cfg, tags });

const security = new SecurityStack(app, `${prefix}-Security`, { env, cfg, tags });

const storage = new StorageStack(app, `${prefix}-Storage`, {
  env,
  cfg,
  tags,
  kmsKey: security.kmsKey,
});

const ecr = new EcrStack(app, `${prefix}-ECR`, { env, cfg, tags });

const database = new DatabaseStack(app, `${prefix}-Database`, {
  env,
  cfg,
  tags,
  vpc: networking.vpc,
  kmsKey: security.kmsKey,
  hasIsolatedSubnets: networking.hasIsolatedSubnets,
});

const codebuild = new CodeBuildStack(app, `${prefix}-CodeBuild`, {
  env,
  cfg,
  tags,
  sourceBucket: storage.sourceBucket,
  ecrRepos: ecr.repos,
});

new AgentRuntimeBuildStack(app, `${prefix}-AgentRuntimeBuild`, {
  env,
  cfg,
  tags,
  artifactsBucket: storage.artifactsBucket,
});

const ecs = new EcsStack(app, `${prefix}-ECS`, {
  env,
  cfg,
  tags,
  vpc: networking.vpc,
  kmsKey: security.kmsKey,
  taskRole: security.ecsTaskRole,
  ecrRepos: ecr.repos,
  dbCluster: database.dbCluster,
  dbSecret: database.dbSecret,
  dbSecurityGroup: database.dbSecurityGroup,
  redis: database.redis,
  redisSecurityGroup: database.redisSecurityGroup,
  dynamoTables: database.dynamoTables,
  artifactsBucket: storage.artifactsBucket,
  dataBucket: storage.dataBucket,
  agentcoreRole: security.agentcoreRole,
});

new FrontendStack(app, `${prefix}-Frontend`, {
  env,
  cfg,
  tags,
  alb: ecs.alb,
  albSecurityGroup: ecs.albSecurityGroup,
});

new MonitoringStack(app, `${prefix}-Monitoring`, {
  env,
  cfg,
  tags,
  alb: ecs.alb,
  dbCluster: database.dbCluster,
  redis: database.redis,
  services: ecs.services,
});

// Apply tags to every resource
for (const [k, v] of Object.entries(tags)) {
  cdk.Tags.of(app).add(k, v);
}
