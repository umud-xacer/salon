// Xodim kabineti: bildirishnomalar (mijoz javob bermadi, yangi bron, bekor qilindi ...)
import { Text, View } from 'react-native';

import { t } from '../../src/i18n';
import { useTheme, useTopInset, useType } from '../../src/ui';
import Inbox from '../inbox';

export default function StaffInbox() {
  const top = useTopInset(12);
  const ty = useType();
  const { c } = useTheme();
  return (
    <View style={{ flex: 1, backgroundColor: c.bg, paddingTop: top }}>
      <Text style={[ty.display, { paddingHorizontal: 16, marginBottom: 4 }]}>{t("Bildirishnomalar")}</Text>
      <Inbox staff />
    </View>
  );
}
