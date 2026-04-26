import { EnvConfig } from './types';
import { devConfig } from './dev';
import { stagingConfig } from './staging';
import { prodConfig } from './prod';

const CONFIGS: Record<string, EnvConfig> = {
  dev: devConfig,
  staging: stagingConfig,
  prod: prodConfig,
};

export function loadConfig(envName: string): EnvConfig {
  const cfg = CONFIGS[envName];
  if (!cfg) {
    throw new Error(
      `Unknown envName="${envName}". Known: ${Object.keys(CONFIGS).join(', ')}`,
    );
  }
  return cfg;
}

export { EnvConfig };
