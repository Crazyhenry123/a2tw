import { EnvConfig } from './types';

export const prodConfig: EnvConfig = {
  envName: 'prod',
  region: process.env.CDK_DEFAULT_REGION || 'us-east-1',
  account: process.env.CDK_DEFAULT_ACCOUNT,

  vpc: {
    cidr: '10.40.0.0/16',
    maxAzs: 3,
    natGateways: 2,
  },

  aurora: {
    minAcu: 2,
    maxAcu: 32,
    backupRetentionDays: 35,
  },

  redis: {
    nodeType: 'cache.r7g.large',
    numNodes: 2,
  },

  ecs: {
    cpu: 512,
    memoryMiB: 1024,
    desiredCount: 2,
    maxCount: 10,
    containerInsights: true,
  },

  logs: {
    retentionDays: 90,
  },

  alarms: {
    alb5xxThreshold: 10,
  },

  frontend: {
    enableCloudFront: true,
    priceClass: 'PriceClass_200',
    allowLocalDevOrigin: false,
    localDevOrigin: 'http://localhost:3000',
  },
};
