// Pastki menyu (Figma "Bottom nav"): Bosh sahifa, Qidiruv (xarita + ro'yxat), Bronlar, Profil
import { Tabs } from 'expo-router';
import type { BottomTabBarProps } from 'expo-router/build/layouts/Tabs';
import { useEffect, useState } from 'react';
import { Pressable, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '../../src/auth';
import { t } from '../../src/i18n';
import { SupportFab } from '../../src/SupportFab';
import { font, Icon, IconName, useTheme } from '../../src/ui';

const TABS: Record<string, { label: string; on: IconName; off: IconName }> = {
  index: { label: t("Bosh sahifa"), on: 'home', off: 'home-outline' },
  map: { label: t("Qidiruv"), on: 'search', off: 'search-outline' },
  bookings: { label: t("Bronlar"), on: 'calendar', off: 'calendar-outline' },
  profile: { label: t("Profil"), on: 'person', off: 'person-outline' },
};

type BarInfo = { h: number; route: string };

function TabBar({ state, navigateToTab, onInfo }: BottomTabBarProps & { onInfo: (i: Partial<BarInfo>) => void }) {
  const { c } = useTheme();
  const { bottom } = useSafeAreaInsets();
  const { me } = useAuth();
  const initial = (me?.user.full_name?.trim()[0] ?? 'C').toUpperCase();
  const route = state.routes[state.index]?.name ?? '';
  useEffect(() => { onInfo({ route }); }, [route, onInfo]);
  return (
    <View onLayout={(e) => onInfo({ h: e.nativeEvent.layout.height })}
      style={{ flexDirection: 'row', backgroundColor: c.bg, borderTopWidth: 1, borderTopColor: c.line,
      paddingTop: 10, paddingBottom: Math.max(bottom, 10) + 4 }}>
      {state.routes.map((route, i) => {
        const tab = TABS[route.name];
        if (!tab) return null;
        const on = state.index === i;
        const color = on ? c.accent : c.text;
        return (
          <Pressable key={route.key} onPress={() => navigateToTab(route.key)} accessibilityRole="tab"
            accessibilityState={{ selected: on }} accessibilityLabel={tab.label}
            style={{ flex: 1, alignItems: 'center', gap: 4 }}>
            {route.name === 'profile' ? (
              <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: on ? c.accent : '#0F5C4C',
                alignItems: 'center', justifyContent: 'center' }}>
                <Text style={{ color: '#FFFFFF', fontSize: 14, ...font('600') }}>{initial}</Text>
              </View>
            ) : <Icon name={on ? tab.on : tab.off} size={26} color={color} />}
            <Text style={{ fontSize: 12, color, letterSpacing: -0.3, ...font(on ? '600' : '500') }}>{tab.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export default function TabsLayout() {
  const { c } = useTheme();
  const [area, setArea] = useState({ w: 0, h: 0 });
  const [bar, setBar] = useState<BarInfo>({ h: 0, route: 'index' });
  const [onInfo] = useState(() => (i: Partial<BarInfo>) =>
    setBar((b) => (i.h ?? b.h) === b.h && (i.route ?? b.route) === b.route ? b : { ...b, ...i }));
  // Yordam boti tugmasi: butun ekran ustidagi qatlamda, suriladi (src/SupportFab). Xarita va Bronlar ekranining
  // o'z tugmalari bor — u yerda ko'rsatilmaydi.
  return (
    <View style={{ flex: 1 }} onLayout={(e) => setArea({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}>
    <Tabs tabBar={(props) => <TabBar {...props} onInfo={onInfo} />}
      screenOptions={{ headerShown: false, sceneStyle: { backgroundColor: c.bg }, animation: 'shift' }}>
      <Tabs.Screen name="index" />
      <Tabs.Screen name="map" />
      <Tabs.Screen name="bookings" />
      <Tabs.Screen name="profile" />
    </Tabs>
    <View pointerEvents="box-none" style={{ position: 'absolute', left: 0, top: 0, right: 0, bottom: 0 }}>
      <SupportFab area={area} bottomBar={bar.h} visible={bar.h > 0 && ['index', 'profile'].includes(bar.route)} />
    </View>
    </View>
  );
}
