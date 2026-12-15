import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, RefreshControl, View } from 'react-native';

import { api, BusinessCard } from '../src/api';
import { useFavorites } from '../src/favorites';
import { SalonCard } from '../src/SalonCard';
import { EmptyState, ErrorText, FadeIn, useBottomSpace, useShared, useTheme } from '../src/ui';

import { t } from "../src/i18n";
import { useOnReconnect } from '../src/connection';
import { LIST_PERF } from '../src/motion';
export default function Favorites() {
  const router = useRouter();
  const shared = useShared();
  const { c } = useTheme();
  const favorites = useFavorites();
  const [items, setItems] = useState<BusinessCard[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottom = useBottomSpace(8);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setItems(await api<BusinessCard[]>('/me/favorites'));
    } catch {
      setError(t("Yuklab bo'lmadi"));
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(useCallback(() => {
    load();
  }, [load]));
  useOnReconnect(() => { load(); });

  const shown = items.filter((b) => favorites.has(b.id));

  return (
    <View style={shared.screen}>
      <ErrorText text={error} />
      <FlatList
        {...LIST_PERF}
        data={shown}
        keyExtractor={(b) => String(b.id)}
        contentContainerStyle={{ paddingBottom: bottom }}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={load} tintColor={c.accent} />}
        ListEmptyComponent={loading ? undefined : (
          <EmptyState icon="heart-outline" title={t("Sevimli muassasalar yo'q")} text={t("Yoqqan muassasangiz sahifasidagi ♡ ni bosing")}
            action={t("Muassasalarni ko'rish")} onAction={() => router.navigate('/')} />
        )}
        renderItem={({ item, index }) => (
          <FadeIn delay={Math.min(index, 6) * 40}>
            <SalonCard item={item} favorite onToggleFavorite={() => favorites.toggle(item.id)}
              onOpen={() => router.push({ pathname: '/business/[slug]', params: { slug: item.slug } })} />
          </FadeIn>
        )}
      />
    </View>
  );
}
