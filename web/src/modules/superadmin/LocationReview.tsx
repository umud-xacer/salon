// Super Admin: direktor qo'ygan lokatsiyani ko'rib chiqish — ilovadagi va yangi joy yonma-yon, xarita, tasdiqlash / rad etish (sql/089).
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { adminApproveLocation, adminRejectLocation } from "../../api/onboarding";
import type { BusinessAdmin, LocationRequest } from "../../api/types";
import { formatDate, formatTime } from "../../components/format";
import { Button, ErrorNote, inputClass } from "../../components/ui";
import { t } from "../../i18n";
import { LocationPicker } from "./Maps";

type Place = { region: string | null; city: string | null; address: string | null };
export const placeText = (p: Place) => [p.region, p.city, p.address].filter(Boolean).join(", ");

const distance = (m: number) => (m < 1000 ? t("{a} m", { a: m }) : t("{a} km", { a: (m / 1000).toFixed(1) }));

export function LocationReview({ business: b, request: q, onDone }: {
  business: BusinessAdmin; request: LocationRequest; onDone: () => void;
}) {
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const approve = useMutation({ mutationFn: () => adminApproveLocation(q.id), onSuccess: onDone });
  const reject = useMutation({ mutationFn: () => adminRejectLocation(q.id, reason.trim()), onSuccess: onDone });
  const busy = approve.isPending || reject.isPending;
  const error = approve.error ?? reject.error;
  return (
    <div className="space-y-3 text-sm">
      <dl className="space-y-1">
        <div><dt className="inline text-muted">{t("Ilovada hozir")}: </dt>
          <dd className="inline">{b.lat === null ? t("lokatsiya yo'q — ko'rinmaydi") : placeText(b) || "—"}</dd></div>
        <div><dt className="inline text-muted">{t("Yangi joy")}: </dt>
          <dd className="inline font-medium text-navy">{placeText(q) || "—"}</dd></div>
        {q.moved_m !== null && (
          <div className="text-muted">{q.moved_m > 0 ? t("Nuqta {a} ga siljigan", { a: distance(q.moved_m) }) : t("Nuqta o'zgarmagan, faqat manzil matni")}</div>
        )}
        <div className="text-xs text-muted">{t("Yuborilgan: {a}", { a: `${formatDate(q.submitted_at)} ${formatTime(q.submitted_at)}` })}</div>
      </dl>
      {q.lat !== null ? <LocationPicker readOnly lat={q.lat} lng={q.lng} onChange={() => undefined} />
        : <p className="rounded-lg bg-amber-50 px-3 py-2 text-amber-800">{t("Direktor xaritada nuqta belgilamagan — tasdiqlansa ham muassasa ilovada ko'rinmaydi.")}</p>}
      {rejecting && (
        <label className="block">{t("Sabab (direktorga ko'rsatiladi)")}
          <textarea className={inputClass} rows={2} maxLength={500} value={reason} autoFocus onChange={(e) => setReason(e.target.value)} />
        </label>
      )}
      {error != null && <ErrorNote error={error} />}
      <div className="flex flex-wrap justify-end gap-2">
        {rejecting ? (
          <>
            <Button type="button" variant="secondary" onClick={() => setRejecting(false)}>{t("Orqaga")}</Button>
            <Button type="button" variant="danger" disabled={busy} onClick={() => reject.mutate()}>{t("Rad etish")}</Button>
          </>
        ) : (
          <>
            <Button type="button" variant="danger" disabled={busy} onClick={() => setRejecting(true)}>{t("Rad etish")}</Button>
            <Button type="button" disabled={busy} onClick={() => approve.mutate()}>{t("Lokatsiyani tasdiqlash")}</Button>
          </>
        )}
      </div>
    </div>
  );
}
