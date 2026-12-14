// Ko'chadan kelgan mijoz: kim xizmat qildi, nima qilindi, chegirma/bonus, to'lov — bitta oyna, bitta "Saqlash".
// Ism va telefon ixtiyoriy. Kalendardagi "Tezkor qabul"dan farqi: xizmat tugagan, usta hozir band bo'lsa ham yoziladi.
import { useMutation, useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";

import { api, json } from "../../api/client";
import type { Membership, ReceptionOptions } from "../../api/types";
import { formatMoney, METHOD_LABELS, normalizePhone } from "../../components/format";
import { Modal } from "../../components/Modal";
import { Button, Empty, ErrorNote, inputClass, Spinner } from "../../components/ui";
import { useVocab } from "../vocab";
import { MoneyInput } from "./MoneyInput";

import { t } from "../../i18n";

export function CashWalkInDialog({ membership, onClose, onSaved }: {
  membership: Membership;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const b = membership.business_id;
  const v = useVocab();
  const key = useRef(crypto.randomUUID());      // bitta oyna — bitta yozuv: tarmoq uzilib qayta yuborilsa ham dublikat yo'q
  const [member, setMember] = useState<number | null>(null);
  const [picked, setPicked] = useState<number[]>([]);
  const [discount, setDiscount] = useState(0);
  const [bonus, setBonus] = useState(0);
  const [method, setMethod] = useState<string>("cash");        // "" — keyinroq to'laydi (qarz)
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [note, setNote] = useState("");

  const options = useQuery({
    queryKey: ["reception-options", b],
    queryFn: () => api<ReceptionOptions>(`/businesses/${b}/reception/options`),
  });
  const staff = options.data?.staff.filter((s) => s.service_ids.length > 0) ?? [];
  const who = staff.find((s) => s.id === member) ?? (staff.length === 1 ? staff[0] : null);
  const services = options.data?.services.filter((s) => who?.service_ids.includes(s.id)) ?? [];
  const priceOf = (id: number) => who?.prices[id] ?? services.find((s) => s.id === id)?.price ?? 0;
  const chosen = picked.filter((id) => services.some((s) => s.id === id));
  const price = chosen.reduce((sum, id) => sum + priceOf(id), 0);
  const total = price - discount - bonus;

  const save = useMutation({
    mutationFn: () => api(`/businesses/${b}/cash/walk-in`, json("POST", {
      key: key.current, member_id: who?.id, service_ids: chosen, expected_price: price, discount, bonus,
      method: method || null, client_name: name.trim() || null,
      client_phone: phone.trim() ? normalizePhone(phone) : null, note: note.trim() || null,
    })),
    onSuccess: onSaved,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (chosen.length > 0 && total >= 0 && !save.isPending) save.mutate();
  };
  const chip = (on: boolean) => `rounded-full border px-3 py-1.5 text-sm ${on
    ? "border-primary bg-primary text-white" : "border-line bg-white hover:bg-page"}`;

  return (
    <Modal title={t("Ko'chadan kelgan mijoz")} onClose={onClose}>
      {options.isPending && <Spinner />}
      {options.error && <ErrorNote error={options.error} />}
      {options.data && staff.length === 0 && <Empty>{t("Avval xodimga xizmat biriktiring, keyin mijoz yozish mumkin.")}</Empty>}
      {staff.length > 0 && (
        <form onSubmit={submit} className="space-y-4">
          <fieldset>
            <legend className="mb-1.5 text-sm font-medium">{t("1. Kim xizmat qildi?")}</legend>
            <div className="flex flex-wrap gap-2">
              {staff.map((s) => (
                <button key={s.id} type="button" aria-pressed={who?.id === s.id} className={chip(who?.id === s.id)}
                  onClick={() => setMember(s.id)}>{s.full_name}</button>
              ))}
            </div>
          </fieldset>

          {who && (
            <fieldset>
              <legend className="mb-1.5 text-sm font-medium">{t("2. Nima qilindi?")}</legend>
              <select className={`${inputClass} mt-0`} value="" aria-label={t("Xizmat tanlang")}
                onChange={(e) => setPicked([...chosen, Number(e.target.value)])}>
                <option value="">{chosen.length ? t("Yana xizmat qo'shish") : t("Xizmat tanlang")}</option>
                {services.filter((s) => !chosen.includes(s.id)).map((s) => (
                  <option key={s.id} value={s.id}>{s.name} · {formatMoney(priceOf(s.id))}</option>
                ))}
              </select>
              {chosen.length > 0 && (
                <ul className="mt-2 divide-y divide-line rounded-lg border border-line text-sm">
                  {chosen.map((id) => {
                    const s = services.find((x) => x.id === id)!;
                    return (
                      <li key={id} className="flex items-center gap-3 px-3 py-2">
                        <span className="min-w-0 flex-1 break-words">{s.name}</span>
                        <span className="tabular-nums">{formatMoney(priceOf(id))}</span>
                        <button type="button" aria-label={t("{a} — olib tashlash", { a: s.name })} className="text-muted hover:text-danger"
                          onClick={() => setPicked(chosen.filter((x) => x !== id))}><X size={16} aria-hidden /></button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </fieldset>
          )}

          {chosen.length > 0 && (
            <>
              <div className="grid grid-cols-2 gap-3">
                <MoneyInput label={t("Chegirma, so'm")} value={discount} onChange={setDiscount} max={price - bonus} />
                <MoneyInput label={t("Bonus, so'm")} value={bonus} onChange={setBonus} max={price - discount} />
              </div>
              <div className="rounded-lg bg-page px-3 py-2.5">
                <p className="flex items-baseline justify-between gap-3">
                  <span className="text-sm">{t("Mijozdan olinadi")}</span>
                  <b className={`text-lg tabular-nums ${total < 0 ? "text-danger" : "text-navy"}`}>{formatMoney(Math.max(total, 0))}</b>
                </p>
                {total < 0 && <p className="text-xs text-danger">{t("Chegirma va bonus narxdan oshib ketdi")}</p>}
              </div>
              {total > 0 && (
                <fieldset>
                  <legend className="mb-1.5 text-sm font-medium">{t("3. Qanday to'ladi?")}</legend>
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(METHOD_LABELS).map(([code, label]) => (
                      <button key={code} type="button" aria-pressed={method === code} className={chip(method === code)}
                        onClick={() => setMethod(code)}>{label}</button>
                    ))}
                    <button type="button" aria-pressed={method === ""} className={chip(method === "")}
                      onClick={() => setMethod("")}>{t("Keyin to'laydi (qarz)")}</button>
                  </div>
                </fieldset>
              )}
              <details className="text-sm">
                <summary className="cursor-pointer text-primary">{t("Ism va telefon (shart emas)")}</summary>
                <div className="mt-2 grid gap-3 sm:grid-cols-2">
                  <label className="block">{v.clientOne}{" "}{t("ismi")}
                    <input className={inputClass} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
                  </label>
                  <label className="block">{t("Telefon")}
                    <input className={inputClass} type="tel" placeholder="90 123 45 67" value={phone} onChange={(e) => setPhone(e.target.value)} />
                  </label>
                  <label className="block sm:col-span-2">{t("Izoh")}
                    <input className={inputClass} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
                  </label>
                </div>
              </details>
            </>
          )}

          {save.error && <ErrorNote error={save.error} />}
          <Button type="submit" className="w-full" disabled={chosen.length === 0 || total < 0 || save.isPending}>
            {total > 0 && method ? t("Saqlash · {a} olindi", { a: formatMoney(total) }) : t("Saqlash")}
          </Button>
        </form>
      )}
    </Modal>
  );
}
