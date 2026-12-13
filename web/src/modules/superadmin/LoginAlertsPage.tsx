// Super Admin: panelga kirishlar va ikkala raqamning Telegram holati (backend: app/api/v1/login_alerts.py, sql/083).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Copy, ExternalLink, MonitorSmartphone, Send, ShieldAlert } from "lucide-react";
import QRCode from "qrcode";
import { useEffect, useState } from "react";

import { api } from "../../api/client";
import { formatDate, formatTime } from "../../components/format";
import { Badge, Button, Card, Empty, ErrorNote, PageTitle, Spinner } from "../../components/ui";
import { t } from "../../i18n";
import { LOGIN_ALERTS_COUNT_KEY } from "./loginAlertsKey";

type PhoneStatus = "ok" | "unverified" | "mismatch" | "off" | "no_account";
type Delivery = { phone: string; status: "sent" | "retry" | "blocked" | "failed" | PhoneStatus };
type Attempt = { id: number; created_at: string; ip: string | null; device: string | null; reason: "wrong_password" | "wrong_code" | "locked" };
type TestStatus = "sent" | "blocked" | "failed";
interface Alerts {
  available: boolean;
  phones: { phone: string; status: PhoneStatus }[];
  items: {
    id: number; created_at: string; unread: boolean; ip: string | null; device: string | null;
    code_to: string | null; telegram: Delivery[] | null; expired: boolean;
  }[];
  attempts: Attempt[];
}

const KEY = ["superadmin", "login-alerts"];

const PHONE_NOTE: Record<PhoneStatus, string> = {
  ok: t("Telegram ulangan — kirish xabari shu yerga keladi"),
  unverified: t("Telegram ulangan, lekin raqami tasdiqlanmagan"),
  mismatch: t("Boshqa raqamli Telegram ulangan — unga xabar yuborilmaydi"),
  off: t("Telegram ulanmagan — bu raqamga xabar kelmaydi"),
  no_account: t("Bu raqam Chronix'da ro'yxatdan o'tmagan. Avval shu raqam bilan ilovaga bir marta kiring"),
};

function DeliveryBadge({ d }: { d: Delivery }) {
  if (d.status === "sent") return <Badge tone="green">{t("{a}: yetkazildi", { a: d.phone })}</Badge>;
  if (d.status === "failed") return <Badge tone="red">{t("{a}: yuborilmadi", { a: d.phone })}</Badge>;
  if (d.status === "blocked") return <Badge tone="red">{t("{a}: bot bloklangan", { a: d.phone })}</Badge>;
  if (d.status === "retry") return <Badge tone="amber">{t("{a}: qayta yuborilmoqda", { a: d.phone })}</Badge>;
  if (d.status === "mismatch") return <Badge tone="amber">{t("{a}: boshqa raqamli Telegram", { a: d.phone })}</Badge>;
  if (d.status === "no_account") return <Badge tone="amber">{t("{a}: Chronix'da ro'yxatdan o'tmagan", { a: d.phone })}</Badge>;
  return <Badge tone="amber">{t("{a}: Telegram ulanmagan", { a: d.phone })}</Badge>;
}

const ATTEMPT: Record<Attempt["reason"], string> = {
  wrong_password: t("Parol noto'g'ri"),
  wrong_code: t("Parol to'g'ri, Telegram kodi noto'g'ri"),
  locked: t("Vaqtincha bloklandi"),
};
const TEST_NOTE: Record<TestStatus, string> = {
  sent: t("Sinov xabari yetkazildi — Telegram'ni tekshiring"),
  blocked: t("Bot bloklangan. Shu raqamli Telegram'da Chronix botini oching va «Start» ni bosing, keyin qayta tekshiring."),
  failed: t("Telegram hozir javob bermadi. Birozdan keyin qayta tekshiring."),
};

/** Ulash havolasi. Panel odatda boshqa qurilmada ochiq bo'ladi — shuning uchun QR va nusxalash birinchi o'rinda */
function LinkBox({ url, phone, minutes }: { url: string; phone: string; minutes: number }) {
  const [qr, setQr] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    let alive = true;
    QRCode.toDataURL(url, { width: 320, margin: 2, color: { dark: "#0a1650", light: "#ffffff" } })
      .then((x) => alive && setQr(x)).catch(() => alive && setQr(null));
    return () => { alive = false; };
  }, [url]);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { /* brauzer ruxsat bermasa — QR va "ochish" tugmasi qoladi */ }
  };
  return (
    <div className="flex w-full flex-wrap items-center gap-4 rounded-lg border border-line bg-page p-3">
      {qr && <img src={qr} alt={t("Ulash havolasi QR-kodi")} className="h-36 w-36 shrink-0 rounded-md" />}
      <div className="min-w-0 flex-1 basis-56 space-y-2">
        <p className="text-sm text-navy">{t("{a} raqamli telefon kamerasi bilan QR-kodni skanerlang yoki havolani o'sha telefonga yuboring.", { a: phone.replaceAll(" ", "\u00a0") })}</p>
        <p className="text-xs text-muted">{t("Havola {a} daqiqa ishlaydi. Ulangach, holat shu yerda o'zi yangilanadi.", { a: minutes })}</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" className="flex items-center gap-1.5" onClick={copy}>
            {copied ? <Check size={15} aria-hidden /> : <Copy size={15} aria-hidden />}{copied ? t("Nusxa olindi") : t("Havolani nusxalash")}
          </Button>
          <a href={url} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center gap-1.5 px-2 text-sm text-primary hover:underline">
            <ExternalLink size={15} aria-hidden />{t("Shu qurilmada ochish")}
          </a>
        </div>
      </div>
    </div>
  );
}

function Attempts({ items }: { items: Attempt[] }) {
  if (items.length === 0) return null;
  return (
    <Card>
      <h2 className="flex items-center gap-2 font-semibold text-navy"><ShieldAlert size={18} aria-hidden />{t("Muvaffaqiyatsiz urinishlar")}</h2>
      <p className="mt-0.5 text-xs text-muted">{t("Kirilmagan urinishlar: parol yoki kod noto'g'ri kiritilgan. Bular Telegram'ga yuborilmaydi.")}</p>
      {items.some((a) => a.reason === "wrong_code") && (
        <p className="mt-2 text-sm text-danger">{t("Parolingizni bilgan odam kirishga uringan bo'lishi mumkin. Bu siz bo'lmasangiz — parolni darhol almashtiring.")}</p>
      )}
      <ul className="mt-2 divide-y divide-line text-sm">
        {items.map((a) => (
          <li key={a.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
            <span className="tabular-nums text-navy">{formatDate(a.created_at)} {formatTime(a.created_at)}</span>
            <Badge tone={a.reason === "wrong_password" ? "amber" : "red"}>{ATTEMPT[a.reason]}</Badge>
            <span className="min-w-0 break-words text-muted">{[a.device ?? t("Noma'lum qurilma"), a.ip && `IP ${a.ip}`].filter(Boolean).join(" · ")}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Phones({ data }: { data: Alerts }) {
  const link = useMutation({
    mutationFn: (index: number) =>
      api<{ url: string; expires_in: number }>(`/superadmin/login-alerts/phones/${index}/link`, { method: "POST" }),
  });
  const test = useMutation({
    mutationFn: (index: number) =>
      api<{ status: TestStatus }>(`/superadmin/login-alerts/phones/${index}/test`, { method: "POST" }),
  });
  return (
    <Card>
      <h2 className="font-semibold text-navy">{t("Xabar boradigan raqamlar")}</h2>
      <p className="mt-0.5 text-xs text-muted">{t("Panelga har bir kirish haqida shu raqamlarning hammasiga Telegram orqali xabar yuboriladi.")}</p>
      {!data.available && <p role="alert" className="mt-2 text-sm text-danger">{t("Telegram bot sozlanmagan")}</p>}
      <ul className="mt-2 divide-y divide-line text-sm">
        {data.phones.map((p, i) => (
          <li key={p.phone} className="flex flex-wrap items-center gap-x-3 gap-y-2 py-2.5">
            {p.status === "ok" ? <Check size={18} className="shrink-0 text-success" aria-hidden />
              : <AlertTriangle size={18} className="shrink-0 text-warning" aria-hidden />}
            <div className="min-w-0 flex-1 basis-52">
              <p className="font-medium tabular-nums text-navy">{p.phone}</p>
              <p className="text-xs text-muted">{PHONE_NOTE[p.status]}</p>
              {test.variables === i && test.data && (
                <p role="status" className={`mt-0.5 text-xs ${test.data.status === "sent" ? "text-success" : "text-danger"}`}>{TEST_NOTE[test.data.status]}</p>
              )}
            </div>
            {data.available && (p.status === "ok" || p.status === "unverified") && (
              <Button variant="secondary" disabled={test.isPending} onClick={() => test.mutate(i)}>{t("Sinov xabari")}</Button>
            )}
            {data.available && p.status !== "ok" && p.status !== "no_account" && (
              <Button variant="secondary" className="flex items-center gap-1.5" disabled={link.isPending} onClick={() => link.mutate(i)}>
                <Send size={15} aria-hidden />{p.status === "unverified" ? t("Raqamni tasdiqlash") : t("Telegram'ni ulash")}
              </Button>
            )}
            {link.variables === i && link.data && p.status !== "ok" && (
              <LinkBox url={link.data.url} phone={p.phone} minutes={Math.round(link.data.expires_in / 60)} />
            )}
          </li>
        ))}
      </ul>
      {data.phones.length < 2 && (
        <p role="alert" className="mt-1 text-sm text-warning">{t("Ikkinchi raqam server sozlamasida ko'rsatilmagan.")}</p>
      )}
      {data.phones.some((p) => p.status === "off" || p.status === "mismatch" || p.status === "unverified") && (
        <p className="mt-1 text-xs text-muted">
          {t("Havolani aynan shu raqamli Telegram ochilgan qurilmada oching va bot'da «📱 Raqamni yuborish» ni bosing. Boshqa raqam qabul qilinmaydi.")}
        </p>
      )}
      {link.error && <ErrorNote error={link.error} />}
      {test.error && <ErrorNote error={test.error} />}
    </Card>
  );
}

export function LoginAlertsPage() {
  const queryClient = useQueryClient();
  const q = useQuery({ queryKey: KEY, queryFn: () => api<Alerts>("/superadmin/login-alerts"), refetchInterval: 15_000 });
  // O'qilgan deb belgilangandan keyin ham "yangi" belgisi shu tashrifda ko'rinib turadi
  const [fresh, setFresh] = useState<Set<number>>(new Set());
  const unread = q.data?.items.filter((i) => i.unread).map((i) => i.id).join(",") ?? "";
  useEffect(() => {
    if (!unread) return;
    setFresh((old) => new Set([...old, ...unread.split(",").map(Number)]));
    void api("/superadmin/login-alerts/read", { method: "POST" })
      .then(() => queryClient.invalidateQueries({ queryKey: LOGIN_ALERTS_COUNT_KEY }))
      .catch(() => {});                               // belgi keyingi ochilishda yana urinadi
  }, [unread, queryClient]);

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const data = q.data!;
  return (
    <div className="space-y-4">
      <PageTitle title={t("Panelga kirishlar")} hint={t("Super Admin paneliga oxirgi 50 ta kirish. Notanish kirishni ko'rsangiz — parolni darhol almashtiring.")} />
      <Phones data={data} />
      {data.items.length === 0 ? <Empty>{t("Hali yozuv yo'q. Keyingi kirishdan boshlab shu yerda ko'rinadi.")}</Empty> : (
        <Card className="p-0">
          <ul className="divide-y divide-line">
            {data.items.map((a) => (
              <li key={a.id} className="flex gap-3 px-4 py-3 text-sm">
                <MonitorSmartphone size={18} className="mt-0.5 shrink-0 text-muted" aria-hidden />
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="font-medium tabular-nums text-navy">{formatDate(a.created_at)} {formatTime(a.created_at)}</span>
                    {fresh.has(a.id) && <Badge tone="amber">{t("Yangi kirish")}</Badge>}
                  </p>
                  <p className="break-words text-muted">
                    {[a.device ?? t("Noma'lum qurilma"), a.ip && `IP ${a.ip}`, a.code_to && t("kod: {a}", { a: a.code_to.replaceAll(" ", "\u00a0") })].filter(Boolean).join(" · ")}
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {a.telegram ? a.telegram.map((d) => <DeliveryBadge key={d.phone} d={d} />)
                      : a.expired ? <Badge tone="red">{t("Telegram'ga yuborilmadi")}</Badge>
                        : <span className="text-xs text-muted">{t("Telegram'ga hali yuborilmagan")}</span>}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Attempts items={data.attempts} />
    </div>
  );
}
