import type { ThemeConfig } from 'antd';

export const themeTokens = {
  colorPrimary: '#1B65F1',
  colorSuccess: '#22C55E',
  colorWarning: '#F59E0B',
  colorError: '#EF4444',
  colorInfo: '#3B82F6',
  borderRadius: 8,
  fontFamily:
    "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif",
  fontSize: 14,
  sizeStep: 4,
  sizeUnit: 4,
};

export const lightTheme: ThemeConfig = {
  token: {
    ...themeTokens,
    colorBgContainer: '#FFFFFF',
    colorBgLayout: '#F5F5F7',
    colorText: '#1A1A2E',
    colorTextSecondary: '#6B7280',
    colorBorder: '#E5E7EB',
  },
  components: {
    Layout: {
      siderBg: '#FFFFFF',
      headerBg: '#FFFFFF',
      bodyBg: '#F5F5F7',
    },
    Menu: {
      itemBg: 'transparent',
      itemSelectedBg: '#EBF2FF',
      itemSelectedColor: '#1B65F1',
    },
  },
};

export const darkTheme: ThemeConfig = {
  token: {
    ...themeTokens,
    colorBgContainer: '#1E1E2E',
    colorBgLayout: '#11111B',
    colorText: '#CDD6F4',
    colorTextSecondary: '#A6ADC8',
    colorTextTertiary: '#7F849C',
    colorTextQuaternary: '#585B70',
    colorBorder: '#313244',
    colorBgElevated: '#1E1E2E',
    colorBgSpotlight: '#313244',
    colorFill: '#313244',
    colorFillSecondary: '#45475A',
    colorFillTertiary: '#313244',
    colorFillQuaternary: '#1E1E2E',
  },
  components: {
    Layout: {
      siderBg: '#181825',
      headerBg: '#181825',
      bodyBg: '#11111B',
    },
    Menu: {
      itemBg: 'transparent',
      itemColor: '#CDD6F4',
      itemHoverColor: '#CDD6F4',
      itemSelectedBg: '#313244',
      itemSelectedColor: '#89B4FA',
      groupTitleColor: '#A6ADC8',
    },
    Card: {
      colorBgContainer: '#1E1E2E',
      colorBorderSecondary: '#313244',
    },
    Table: {
      colorBgContainer: '#1E1E2E',
      headerBg: '#181825',
      headerColor: '#CDD6F4',
      rowHoverBg: '#313244',
      borderColor: '#313244',
    },
    Input: {
      colorBgContainer: '#313244',
      colorBorder: '#45475A',
      colorText: '#CDD6F4',
      colorTextPlaceholder: '#7F849C',
    },
    Select: {
      colorBgContainer: '#313244',
      colorBorder: '#45475A',
      colorText: '#CDD6F4',
      optionSelectedBg: '#313244',
    },
    Button: {
      defaultBg: '#313244',
      defaultColor: '#CDD6F4',
      defaultBorderColor: '#45475A',
    },
    Modal: {
      contentBg: '#1E1E2E',
      headerBg: '#1E1E2E',
      titleColor: '#CDD6F4',
    },
    Descriptions: {
      labelBg: '#181825',
      contentColor: '#CDD6F4',
      titleColor: '#CDD6F4',
    },
    Tabs: {
      itemColor: '#A6ADC8',
      itemSelectedColor: '#89B4FA',
      inkBarColor: '#89B4FA',
    },
    Tag: {
      defaultBg: '#313244',
      defaultColor: '#CDD6F4',
    },
    Statistic: {
      contentColor: '#CDD6F4',
      titleColor: '#A6ADC8',
    },
    Steps: {
      colorText: '#CDD6F4',
      colorTextDescription: '#A6ADC8',
    },
    Breadcrumb: {
      itemColor: '#A6ADC8',
      lastItemColor: '#CDD6F4',
      linkColor: '#89B4FA',
      separatorColor: '#585B70',
    },
    Divider: {
      colorSplit: '#313244',
    },
    Empty: {
      colorText: '#A6ADC8',
      colorTextDisabled: '#585B70',
    },
  },
};
