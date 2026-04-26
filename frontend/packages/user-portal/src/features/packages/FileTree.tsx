import React, { useMemo, useState } from 'react';
import { Typography } from 'antd';
import {
  FileOutlined, FolderOutlined, FolderOpenOutlined,
  FileTextOutlined, CodeOutlined, FileZipOutlined,
  ExclamationCircleTwoTone, CheckCircleTwoTone,
} from '@ant-design/icons';

const { Text } = Typography;

export interface FileTreeEntry {
  path: string;
  modified: boolean;
  hasError: boolean;
  hasWarning: boolean;
  reviewed: boolean;
}

interface TreeNode {
  name: string;
  path: string;
  children: Record<string, TreeNode>;
  file?: FileTreeEntry;
}

export interface FileTreeProps {
  entries: FileTreeEntry[];
  activePath: string | null;
  onSelect: (path: string) => void;
}

function buildTree(entries: FileTreeEntry[]): TreeNode {
  const root: TreeNode = { name: '', path: '', children: {} };
  for (const entry of entries) {
    const parts = entry.path.split('/');
    let cursor = root;
    for (let i = 0; i < parts.length; i += 1) {
      const part = parts[i];
      if (!part) continue;
      if (!cursor.children[part]) {
        cursor.children[part] = {
          name: part,
          path: parts.slice(0, i + 1).join('/'),
          children: {},
        };
      }
      cursor = cursor.children[part];
    }
    cursor.file = entry;
  }
  return root;
}

function iconForFile(path: string) {
  if (path.endsWith('.py')) return <CodeOutlined style={{ color: '#3572A5' }} />;
  if (path.endsWith('.json')) return <FileTextOutlined style={{ color: '#F9A825' }} />;
  if (path.endsWith('.md')) return <FileTextOutlined style={{ color: '#6366F1' }} />;
  if (path.endsWith('.cedar')) return <FileTextOutlined style={{ color: '#8B5CF6' }} />;
  if (path.endsWith('.zip')) return <FileZipOutlined style={{ color: '#9ca3af' }} />;
  return <FileOutlined />;
}

interface RowProps {
  node: TreeNode;
  depth: number;
  expanded: Record<string, boolean>;
  setExpanded: (path: string, value: boolean) => void;
  activePath: string | null;
  onSelect: (path: string) => void;
}

function Row({ node, depth, expanded, setExpanded, activePath, onSelect }: RowProps) {
  const isFolder = !node.file;
  const childKeys = Object.keys(node.children).sort((a, b) => {
    const aFolder = !node.children[a].file;
    const bFolder = !node.children[b].file;
    if (aFolder !== bFolder) return aFolder ? -1 : 1;
    return a.localeCompare(b);
  });

  const isOpen = expanded[node.path] ?? true;
  const isActive = !isFolder && activePath === node.path;

  const handleClick = () => {
    if (isFolder) {
      setExpanded(node.path, !isOpen);
    } else {
      onSelect(node.path);
    }
  };

  // Propagate modified/error flags up to folders for visual hint
  const folderHasMod = isFolder && hasDescendantFlag(node, (f) => f.modified);
  const folderHasErr = isFolder && hasDescendantFlag(node, (f) => f.hasError);

  return (
    <div>
      <div
        onClick={handleClick}
        role="button"
        aria-label={node.path || 'root'}
        style={{
          cursor: 'pointer',
          padding: '3px 6px',
          paddingLeft: 6 + depth * 14,
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          background: isActive ? 'var(--ant-color-primary-bg)' : 'transparent',
          borderRadius: 4,
          fontSize: 13,
          userSelect: 'none',
        }}
      >
        {isFolder ? (
          isOpen ? <FolderOpenOutlined style={{ color: '#faad14' }} /> : <FolderOutlined style={{ color: '#faad14' }} />
        ) : (
          iconForFile(node.path)
        )}
        <Text
          style={{
            flex: 1,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
            fontWeight: isActive ? 600 : 400,
            color: isActive ? 'var(--ant-color-primary)' : undefined,
          }}
        >
          {node.name}
        </Text>
        {!isFolder && node.file?.modified && (
          <span
            data-testid={`modified-${node.path}`}
            title="Modified"
            style={{
              width: 8, height: 8, borderRadius: '50%',
              background: '#faad14', flexShrink: 0,
            }}
          />
        )}
        {!isFolder && node.file?.hasError && (
          <ExclamationCircleTwoTone twoToneColor="#ff4d4f" style={{ flexShrink: 0 }} />
        )}
        {!isFolder && !node.file?.hasError && node.file?.reviewed && (
          <CheckCircleTwoTone twoToneColor="#52c41a" style={{ flexShrink: 0, fontSize: 11 }} />
        )}
        {isFolder && folderHasErr && (
          <ExclamationCircleTwoTone twoToneColor="#ff4d4f" style={{ flexShrink: 0 }} />
        )}
        {isFolder && !folderHasErr && folderHasMod && (
          <span
            style={{
              width: 6, height: 6, borderRadius: '50%',
              background: '#faad14', flexShrink: 0,
            }}
          />
        )}
      </div>
      {isFolder && isOpen && childKeys.map((k) => (
        <Row
          key={node.children[k].path}
          node={node.children[k]}
          depth={depth + 1}
          expanded={expanded}
          setExpanded={setExpanded}
          activePath={activePath}
          onSelect={onSelect}
        />
      ))}
    </div>
  );
}

function hasDescendantFlag(node: TreeNode, predicate: (f: FileTreeEntry) => boolean): boolean {
  if (node.file) return predicate(node.file);
  return Object.values(node.children).some((c) => hasDescendantFlag(c, predicate));
}

export default function FileTree({ entries, activePath, onSelect }: FileTreeProps) {
  const tree = useMemo(() => buildTree(entries), [entries]);
  const [expanded, setExpandedState] = useState<Record<string, boolean>>({});

  const setExpanded = (path: string, value: boolean) => {
    setExpandedState((prev) => ({ ...prev, [path]: value }));
  };

  const rootKeys = Object.keys(tree.children).sort((a, b) => {
    const aFolder = !tree.children[a].file;
    const bFolder = !tree.children[b].file;
    if (aFolder !== bFolder) return aFolder ? -1 : 1;
    return a.localeCompare(b);
  });

  return (
    <div style={{ padding: '4px 0', fontFamily: 'system-ui, sans-serif' }}>
      {rootKeys.map((k) => (
        <Row
          key={tree.children[k].path}
          node={tree.children[k]}
          depth={0}
          expanded={expanded}
          setExpanded={setExpanded}
          activePath={activePath}
          onSelect={onSelect}
        />
      ))}
    </div>
  );
}
