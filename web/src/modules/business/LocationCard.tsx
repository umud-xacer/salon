// Direktor: muassasa manzili va xaritadagi joyi. Saqlangani Super Admin tasdiqlagach ilovada ko'rinadi (sql/089).
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, json } from "../../api/client";
import type { BusinessProfile } from "../../api/types";
import { Badge, Button, Card, ErrorNote } from "../../components/ui";
import { t } from "../../i18n";
import { AddressFields, type AddressValue } from "../superadmin/AddressFields";

export function LocationCard({ businessId, profile }: { businessId: number; profile: BusinessProfile }) {
  const queryClient = useQueryClient();
  const q = profile.location_request;
  const shown = q ?? profile;                    // direktor oxirgi saqlaganini ko'radi va davom ettiradi
  const [place, setPlace] = useState<AddressValue>({
    region: shown.region ?? "", city: shown.city ?? "", address: shown.address ?? "", lat: shown.lat, lng: shown.lng,
  });
  const save = useMutation({
    mutationFn: () => api<BusinessProfile>(`/businesses/${businessId}/profile`, json("PATCH", {
      region: place.region || null, city: place.city.trim() || null, address: place.address.trim() || null,
      ...(place.lat !== null ? { lat: place.lat, lng: place.lng } : {}),
    })),
    onSuccess: async (next) => {
      queryClient.setQueryData(["biz-profile", businessId], next);
      await queryClient.invalidateQueries({ queryKey: ["onboarding", businessId] });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-medium">{t("Manzil va lokatsiya")}</h2>
        {q?.status === "pending" ? <Badge tone="amber">{t("Super Admin tasdig'i kutilmoqda")}</Badge>
          : q?.status === "rejected" ? <Badge tone="red">{t("Tasdiqlanmadi")}</Badge>
          : profile.lat !== null ? <Badge tone="green">{t("Tasdiqlangan")}</Badge>
          : <Badge tone="gray">{t("Belgilanmagan")}</Badge>}
      </div>
      {q?.status === "pending" && (
        <p className="mb-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
          {profile.lat !== null ? t("Yangi joy saqlandi. Tasdiqlanguncha ilovada avvalgi joy ko'rinib turadi.")
            : t("Joy saqlandi. Tasdiqlangach muassasa ilovada ko'rina boshlaydi.")}
        </p>
      )}
      {q?.status === "rejected" && (
        <p className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
          {q.reject_reason ? t("Super Admin joyni qaytardi: {a}", { a: q.reject_reason }) : t("Super Admin joyni qaytardi.")}{" "}
          {t("To'g'rilab, qayta saqlang.")}
        </p>
      )}
      <form onSubmit={submit} className="space-y-3">
        <AddressFields value={place} onChange={setPlace} />
        {place.lat === null && <p className="text-xs text-amber-700">{t("Xaritada joyni belgilang — lokatsiyasiz mijoz ilovasida ko'rinmaydi.")}</p>}
        {save.error && <ErrorNote error={save.error} />}
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={save.isPending}>{t("Saqlash")}</Button>
          <span className="text-xs text-muted">{t("Saqlangan joy Super Admin tasdiqlagach ilovaga chiqadi.")}</span>
        </div>
      </form>
    </Card>
  );
}
