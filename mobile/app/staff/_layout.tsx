// Xodim kabineti: pastki menyu — Bronlar (kunlik jadval), Narxlar va Ombor (faqat boshqaruv rollari), Oylik, Bildirishnomalar, Profil.
// Mijoz ekranlariga kirish Navigator'dagi rol himoyasi bilan yopilgan (app/_layout.tsx).
import { Tabs } from 'expo-router';
import { useEffect } from 'react';
import type { BottomTabBarProps } from 'expo-router/build/layouts/Tabs';
import { Pressable, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '../../src/auth';
import { t } from '../../src/i18n';
import { canSeeInventory, canSeePayroll, canSeePrices, canSeeStaffStock, useStaffBusiness } from '../../src/staffBusiness';
import { useStaffUnread } from '../../src/staffNotices';
import { font, Icon, IconName, useTheme } from '../../src/ui';

const TABS: Record<string, { label: string; on: IconName; off: IconName }> = {
  index: { label: t("Bronlar"), on: 'calendar', off: 'calendar-outline' },
  prices: { label: t("Narxlar"), on: 'pricetags', off: 'pricetags-outline' },
  inventory: { label: t("Ombor"), on: 'cube', off: 'cube-outline' },
  payroll: { label: t("Oylik"), on: 'wallet', off: 'wallet-outline' },
  inbox: { label: t("Xabarlar"), on: 'notifications', off: 'notifications-outline' },
  profile: { label: t("Profil"), on: 'person', off: 'person-outline' },
};

function TabBar({ state, navigateToTab }: BottomTabBarProps) {
  const { c } = useTheme();
  const { bottom } = useSafeAreaInsets();
  const { me } = useAuth();
  const { current } = useStaffBusiness(me);
  const unread = useStaffUnread();
  const prices = current ? canSeePrices(current) : false;
  const manager = current ? canSeeInventory(current) : false;
  const stock = manager || (current ? canSeeStaffStock(current) : false);
  const payroll = current ? canSeePayroll(current) : false;
  const pharmacy = current?.business_kind === 'pharmacy';
  const hidden = (name: string) => (name === 'prices' && !prices) || (name === 'inventory' && !stock) || (name === 'payroll' && !payroll);
  // Muassasa almashtirilsa yoki huquq/modul olib qo'yilsa — yashirin bo'limda qolib ketmaslik: Bronlarga qaytadi
  const activeName = state.routes[state.index]?.name;
  const activeHidden = !!activeName && !!current && hidden(activeName);
  const indexKey = state.routes.find((r) => r.name === 'index')?.key;
  useEffect(() => {
    if (activeHidden && indexKey) navigateToTab(indexKey);
  }, [activeHidden, indexKey, navigateToTab]);
  return (
    <View style={{ flexDirection: 'row', backgroundColor: c.bg, borderTopWidth: 1, borderTopColor: c.line,
      paddingTop: 10, paddingBottom: Math.max(bottom, 10) + 4 }}>
      {state.routes.map((route, i) => {
        const tab = TABS[route.name];
        if (!tab || hidden(route.name)) return null;
        const on = state.index === i;
        const color = on ? c.accent : c.text;
        return (
          <Pressable key={route.key} onPress={() => navigateToTab(route.key)} accessibilityRole="tab"
            accessibilityState={{ selected: on }} accessibilityLabel={route.name === 'inbox' && unread ? `${tab.label}: ${unread}` : tab.label} style={{ flex: 1, alignItems: 'center', gap: 4 }}>
            <View>
              <Icon name={on ? tab.on : tab.off} size={26} color={color} />
              {route.name === 'inbox' && unread > 0 && (
                <View style={{ position: 'absolute', top: -5, right: -9, minWidth: 18, height: 18, borderRadius: 9, paddingHorizontal: 4,
                  backgroundColor: c.danger, alignItems: 'center', justifyContent: 'center' }}>
                  <Text style={{ color: '#FFFFFF', fontSize: 10, ...font('800') }}>{unread > 9 ? '9+' : unread}</Text>
                </View>
              )}
            </View>
            <Text style={{ fontSize: 12, color, letterSpacing: -0.3, ...font(on ? '600' : '500') }}>{route.name === 'inventory' ? (!manager ? t("Tovarlarim") : pharmacy ? t("Dorilar") : tab.label) : tab.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export default function StaffLayout() {
  const { c } = useTheme();
  return (
    <Tabs tabBar={(props) => <TabBar {...props} />}
      screenOptions={{ headerShown: false, sceneStyle: { backgroundColor: c.bg }, animation: 'shift' }}>
      <Tabs.Screen name="index" />
      <Tabs.Screen name="prices" />
      <Tabs.Screen name="inventory" />
      <Tabs.Screen name="payroll" />
      <Tabs.Screen name="inbox" />
      <Tabs.Screen name="profile" />
    </Tabs>
  );
}
