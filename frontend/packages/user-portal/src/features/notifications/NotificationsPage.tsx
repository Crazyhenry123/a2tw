import React from 'react';
import { List, Card, Button, Tag, Typography, Space } from 'antd';
import { BellOutlined, CheckOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { useNotifications, useMarkRead } from '@a2tw/api-client';

const { Text } = Typography;

function NotificationsPage() {
  const { data: notifications, isLoading } = useNotifications();
  const markRead = useMarkRead();
  const items = Array.isArray(notifications) ? notifications : [];

  return (
    <div>
      <PageHeader title="Notifications" subtitle="Stay updated on your resources and alerts" />
      <Card>
        <List
          loading={isLoading}
          dataSource={items}
          renderItem={(item: any) => (
            <List.Item
              actions={[
                !item.read && (
                  <Button
                    type="text"
                    size="small"
                    icon={<CheckOutlined />}
                    onClick={() => markRead.mutate(item.id)}
                  >
                    Mark Read
                  </Button>
                ),
              ].filter(Boolean)}
            >
              <List.Item.Meta
                avatar={<BellOutlined style={{ fontSize: 20, color: item.read ? '#9CA3AF' : '#1B65F1' }} />}
                title={
                  <Space>
                    <Text strong={!item.read}>{item.title}</Text>
                    {!item.read && <Tag color="blue">New</Tag>}
                  </Space>
                }
                description={
                  <div>
                    <Text type="secondary">{item.message}</Text>
                    <br />
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {item.created_at ? new Date(item.created_at).toLocaleString() : ''}
                    </Text>
                  </div>
                }
              />
            </List.Item>
          )}
          locale={{ emptyText: 'No notifications' }}
        />
      </Card>
    </div>
  );
}

export default NotificationsPage;
