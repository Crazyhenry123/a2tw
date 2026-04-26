import React from 'react';
import { Tag } from 'antd';

type Status = 'draft' | 'active' | 'running' | 'healthy' | 'warning' | 'error' | 'stopped' | 'pending' | 'approved' | 'rejected' | 'deployed';

const statusConfig: Record<Status, { color: string; label: string }> = {
  draft: { color: 'default', label: 'Draft' },
  active: { color: 'blue', label: 'Active' },
  running: { color: 'processing', label: 'Running' },
  healthy: { color: 'success', label: 'Healthy' },
  warning: { color: 'warning', label: 'Warning' },
  error: { color: 'error', label: 'Error' },
  stopped: { color: 'default', label: 'Stopped' },
  pending: { color: 'orange', label: 'Pending' },
  approved: { color: 'green', label: 'Approved' },
  rejected: { color: 'red', label: 'Rejected' },
  deployed: { color: 'cyan', label: 'Deployed' },
};

interface StatusBadgeProps {
  status: string;
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const config = statusConfig[status as Status] || { color: 'default', label: status };
  return <Tag color={config.color}>{config.label}</Tag>;
}
