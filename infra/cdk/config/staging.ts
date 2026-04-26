import { EnvConfig } from './types';

export const stagingConfig: EnvConfig = {
  envName: 'staging',
  region: process.env.CDK_DEFAULT_REGION || 'us-east-1',
  account: process.env.CDK_DEFAULT_ACCOUNT,

  vpc: {
    cidr: '10.30.0.0/16',
    maxAzs: 2,
    natGateways: 1,
  },

  aurora: {
    minAcu: 1,
    maxAcu: 16,
    backupRetentionDays: 14,
  },

  redis: {
    nodeType: 'cache.t4g.small',
    numNodes: 1,
  },

  ecs: {
    cpu: 512,
    memoryMiB: 1024,
    desiredCount: 2,
    maxCount: 4,
    containerInsights: true,
  },

  logs: {
    retentionDays: 30,
  },

  alarms: {
    alb5xxThreshold: 20,
  },

  frontend: {
    enableCloudFront: true,
    priceClass: 'PriceClass_100',
    allowLocalDevOrigin: true,
    localDevOrigin: 'http://localhost:3000',
  },
};
