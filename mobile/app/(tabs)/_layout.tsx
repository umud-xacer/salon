// Pastki menyu (Figma "Bottom nav"): Bosh sahifa, Qidiruv (xarita + ro'yxat), Bronlar, Profil
import { MaterialCommunityIcons } from '@expo/vector-icons';
import { router, Tabs } from 'expo-router';
import type { BottomTabBarProps } from 'expo-router/build/layouts/Tabs';
import { Pressable, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuth } from '../../src/auth';
import { t } from '../../src/i18n';
import { font, Icon, IconName, useTheme } from '../../src/ui';

const TABS: Record<string, { label: string; on: IconName; off: IconName }> = {
  index: { label: t("Bosh sahifa"), on: 'home', off: 'home-outline' },
  map: { label: t("Qidiruv"), on: 'search', off: 'search-outline' },
  bookings: { label: t("Bronlar"), on: 'calendar', off: 'calendar-outline' },
  profile: { label: t("Profil"), on: 'person', off: 'person-outline' },
};

function TabBar({ state, navigateToTab }: BottomTabBarProps) {
  const { c } = useTheme();
  const { bottom } = useSafeAreaInsets();
  const { me } = useAuth();
  const initial = (me?.user.full_name?.trim()[0] ?? 'C').toUpperCase();
  // Yordam boti: pastki menyu ustida, o'ng chetda ixcham tugma (xarita va bronlar ekranining o'z tugmalari bor — u yerda yo'q)
  const helpOn = ['index', 'profile'].includes(state.routes[state.index]?.name);
  return (
    <View style={{ flexDirection: 'row', backgroundColor: c.bg, borderTopWidth: 1, borderTopColor: c.line,
      paddingTop: 10, paddingBottom: Math.max(bottom, 10) + 4 }}>
      {helpOn && (
        <Pressable onPress={() => router.push('/support')} accessibilityRole="button" accessibilityLabel={t("Yordam")}
          style={({ pressed }) => ({ position: 'absolute', right: 16, bottom: '100%', marginBottom: 14, width: 52, height: 52,
            borderRadius: 26, backgroundColor: '#1f5bff', alignItems: 'center', justifyContent: 'center',
            borderWidth: 3, borderColor: 'rgba(255,255,255,0.85)', transform: [{ scale: pressed ? 0.94 : 1 }],
            shadowColor: '#0a1650', shadowOpacity: 0.35, shadowRadius: 12, shadowOffset: { width: 0, height: 6 }, elevation: 8 })}>
          <MaterialCommunityIcons name="robot-happy-outline" size={26} color="#FFFFFF" />
        </Pressable>
      )}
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
  return (
    <Tabs tabBar={(props) => <TabBar {...props} />}
      screenOptions={{ headerShown: false, sceneStyle: { backgroundColor: c.bg }, animation: 'shift' }}>
      <Tabs.Screen name="index" />
      <Tabs.Screen name="map" />
      <Tabs.Screen name="bookings" />
      <Tabs.Screen name="profile" />
    </Tabs>
  );
}
