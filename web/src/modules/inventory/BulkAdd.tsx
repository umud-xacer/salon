// Omborga ko'p mahsulotni tez qo'shish: tayyor ro'yxatdan belgilash, jadvalda yozish yoki Excel/CSV'dan qo'yish.
// G'oyalar: InvenTree importeri (ustunlarni sarlavha bo'yicha avtomatik moslash, xato qatorlar alohida ko'rsatiladi,
// to'g'rilari saqlanadi), OpenSourcePOS (CSV namunasi), ERPNext (standart o'lchov birliklari ro'yxati).
// Server har qatorni alohida tekshiradi (manfiy qiymat, takror nom, shtrix-kod) — bu yerdagi tekshiruv faqat qulaylik uchun.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Download, Plus, Trash2, Upload } from "lucide-react";
import { useMemo, useRef, useState, type ClipboardEvent } from "react";

import { api, json } from "../../api/client";
import { Modal } from "../../components/Modal";
import { Button, ErrorNote, inputClass, Spinner, Tabs } from "../../components/ui";
import { t } from "../../i18n";

export const UNITS = ["dona", "juft", "quti", "paket", "flakon", "ampula", "karpula", "shpris", "tyubik", "rulon",
  "ml", "l", "mg", "g", "kg", "m", "sm"];

interface Template { name: string; category: string; unit: string; min_qty: number; exists: boolean }
interface BulkResult {
  created: number; duplicates: number; invalid: number;
  rows: { row: number; status: "created" | "duplicate" | "invalid"; message: string | null }[];
}
interface Row {
  key: number; name: string; category: string; unit: string; qty: string; cost: string; sale: string; min: string;
  note?: string; bad?: boolean;
}
type Source = "templates" | "table" | "file";
type Field = "name" | "category" | "unit" | "qty" | "cost" | "sale" | "min";
const ORDER: Field[] = ["name", "category", "unit", "qty", "cost", "sale", "min"];

let seq = 0;
const blank = (unit = "dona", category = ""): Row =>
  ({ key: ++seq, name: "", category, unit, qty: "", cost: "", sale: "", min: "" });

/** "1 200,50" / "1,200.50" / "12 000" -> son. Bo'sh -> 0. Noto'g'ri -> NaN (server ham rad etadi). */
export function parseNum(v: string): number {
  const s = v.replace(/[\s ']/g, "").replace(/so'?m|сум|uzs/gi, "");
  if (!s) return 0;
  const lastComma = s.lastIndexOf(","), lastDot = s.lastIndexOf(".");
  const normalized = lastComma > lastDot
    ? s.replace(/\./g, "").replace(",", ".")          // 1.200,50
    : s.replace(/,/g, "");                            // 1,200.50
  return Number(normalized);
}

// Sarlavha sinonimlari (uz/ru/en): Excel'dan kelgan ustunlar tartibi qanday bo'lmasin, to'g'ri maydonga tushadi
const HEADERS: Record<Field, string[]> = {
  name: ["nomi", "nom", "mahsulot", "dori", "name", "product", "item", "наименование", "название", "товар", "препарат"],
  category: ["kategoriya", "guruh", "category", "group", "категория", "группа"],
  unit: ["birlik", "o'lchov", "olchov", "unit", "uom", "ед", "единица", "ед.изм"],
  qty: ["miqdor", "soni", "qoldiq", "qty", "quantity", "stock", "количество", "кол-во", "остаток"],
  cost: ["tan narxi", "tannarx", "kirim narxi", "cost", "purchase price", "закупочная", "себестоимость", "цена закупки"],
  sale: ["sotuv narxi", "sotish narxi", "narxi", "price", "sale price", "цена продажи", "цена", "розничная"],
  min: ["kam qolish", "minimal", "min", "min qty", "минимум", "мин. остаток"],
};

function matchHeader(cell: string): Field | null {
  const c = cell.trim().toLowerCase().replace(/[“”"]/g, "");
  if (!c) return null;
  // Uzunroq sinonim birinchi: "sotuv narxi" "narxi"dan oldin, "tan narxi" ham
  const all = ORDER.flatMap((f) => HEADERS[f].map((h) => [f, h] as const)).sort((a, b) => b[1].length - a[1].length);
  return all.find(([, h]) => c === h || c.startsWith(h))?.[0] ?? null;
}

function splitLine(line: string, sep: string): string[] {
  if (sep === "\t") return line.split("\t");
  const out: string[] = [];
  let cur = "", quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; }
      else if (ch === '"') quoted = false;
      else cur += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === sep) { out.push(cur); cur = ""; }
    else cur += ch;
  }
  out.push(cur);
  return out;
}

/** Excel'dan nusxa (tab), CSV (; yoki ,) yoki oddiy ro'yxat (har qatorda bitta nom). */
export function parseTable(text: string, unit = "dona"): Row[] {
  const lines = text.replace(/^﻿/, "").split(/\r?\n/).filter((l) => l.trim());
  if (!lines.length) return [];
  const first = lines[0];
  const sep = first.includes("\t") ? "\t" : first.split(";").length > first.split(",").length ? ";" : first.includes(",") ? "," : "\t";
  const head = splitLine(first, sep).map(matchHeader);
  const hasHeader = head.includes("name");
  const map: (Field | null)[] = hasHeader ? head : ORDER;
  return (hasHeader ? lines.slice(1) : lines).map((line) => {
    const r = blank(unit);
    splitLine(line, sep).forEach((cell, i) => {
      const f = map[i];
      if (f) r[f] = cell.trim();
    });
    if (!r.unit) r.unit = unit;
    return r;
  }).filter((r) => r.name);
}

const SAMPLE = "Nomi;Kategoriya;Birlik;Miqdor;Tan narxi;Sotuv narxi;Kam qolish\n" +
  "Shpris 5 ml;Shpris va igna;dona;100;900;0;20\nLidokain 10% sprey;Anestetik;flakon;3;85000;0;1\n";

export function BulkAddDialog({ businessId, onClose }: { businessId: number; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [source, setSource] = useState<Source>("templates");
  const [rows, setRows] = useState<Row[]>(() => [blank()]);
  const [done, setDone] = useState<BulkResult | null>(null);
  const filled = rows.filter((r) => r.name.trim());
  const categories = useQuery({
    queryKey: ["product-categories", businessId],
    queryFn: () => api<string[]>(`/businesses/${businessId}/products/categories`),
  });

  // Shu ro'yxat ichidagi takrorlar (bo'shliq/registr farqisiz) — yuborishdan oldin ko'rinsin
  const dupKeys = useMemo(() => {
    const seen = new Map<string, number>();
    filled.forEach((r) => { const k = r.name.trim().replace(/\s+/g, " ").toLowerCase(); seen.set(k, (seen.get(k) ?? 0) + 1); });
    return new Set([...seen].filter(([, n]) => n > 1).map(([k]) => k));
  }, [filled]);

  const addRows = (more: Row[]) => {
    setRows((prev) => [...prev.filter((r) => r.name.trim()), ...more, blank(more.at(-1)?.unit, more.at(-1)?.category)]);
    setSource("table");
    setDone(null);
  };

  const save = useMutation({
    mutationFn: () => api<BulkResult>(`/businesses/${businessId}/products/bulk`, json("POST", {
      items: filled.map((r) => ({
        name: r.name.trim(), category: r.category.trim() || null, unit: r.unit.trim() || "dona",
        initial_qty: parseNum(r.qty), cost_price: Math.round(parseNum(r.cost)),
        sale_price: Math.round(parseNum(r.sale)), min_qty: parseNum(r.min),
      })),
    })),
    onSuccess: async (res) => {
      // Qo'shilganlar jadvaldan olinadi, o'tmaganlari sababi bilan qoladi — tuzatib qayta yuborish mumkin
      const left = filled.flatMap((r, i) => {
        const x = res.rows.find((y) => y.row === i);
        return !x || x.status === "created" ? [] : [{ ...r, note: x.message ?? "", bad: x.status === "invalid" }];
      });
      setRows([...left, blank()]);
      setDone(res);
      await Promise.all(["products", "inventory-summary", "stock-moves", "product-templates", "product-categories"]
        .map((k) => queryClient.invalidateQueries({ queryKey: [k, businessId] })));
    },
  });

  return (
    <Modal title={t("Ko'p mahsulot qo'shish")} onClose={onClose} wide>
      <datalist id="product-categories">{categories.data?.map((c) => <option key={c} value={c} />)}</datalist>
      <Tabs<Source> value={source} onChange={setSource} tabs={[
        { id: "templates", label: t("Tayyor ro'yxat") },
        { id: "table", label: filled.length ? t("Jadval ({a})", { a: filled.length }) : t("Jadval") },
        { id: "file", label: t("Excel / CSV") },
      ]} />
      {source === "templates" && <TemplatePicker businessId={businessId} onAdd={addRows} />}
      {source === "file" && <FileImport onAdd={addRows} />}
      {source === "table" && (
        <>
          <Grid rows={rows} setRows={setRows} dupKeys={dupKeys} />
          {done && (
            <p className="mt-3 rounded-lg bg-success/10 px-3 py-2 text-sm text-success" role="status">
              {t("{a} ta qo'shildi", { a: done.created })}
              {done.duplicates > 0 && ` · ${t("{a} ta omborda bor edi (o'tkazib yuborildi)", { a: done.duplicates })}`}
              {done.invalid > 0 && ` · ${t("{a} ta qatorda xato — quyida tuzating", { a: done.invalid })}`}
            </p>
          )}
          {save.error && <ErrorNote error={save.error} />}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Button disabled={!filled.length || save.isPending} onClick={() => save.mutate()}>
              {save.isPending ? t("Saqlanmoqda...") : t("{a} ta mahsulotni saqlash", { a: filled.length })}
            </Button>
            <Button variant="secondary" onClick={onClose}>{t("Yopish")}</Button>
            <span className="text-xs text-muted">
              {t("Miqdor kiritilsa, kirim sifatida yoziladi. Omborda bor nomlar qayta qo'shilmaydi.")}
            </span>
          </div>
        </>
      )}
    </Modal>
  );
}

function TemplatePicker({ businessId, onAdd }: { businessId: number; onAdd: (rows: Row[]) => void }) {
  const query = useQuery({
    queryKey: ["product-templates", businessId],
    queryFn: () => api<Template[]>(`/businesses/${businessId}/products/templates`),
  });
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const groups = useMemo(() => {
    const g = new Map<string, Template[]>();
    (query.data ?? []).forEach((x) => g.set(x.category, [...(g.get(x.category) ?? []), x]));
    return [...g];
  }, [query.data]);

  if (query.isPending) return <Spinner />;
  if (query.error) return <ErrorNote error={query.error} />;
  if (!groups.length) {
    return <p className="py-6 text-center text-sm text-muted">{t("Bu muassasa turi uchun tayyor ro'yxat yo'q — Jadval yoki Excel orqali qo'shing.")}</p>;
  }
  const toggle = (names: string[], on: boolean) => setPicked((prev) => {
    const next = new Set(prev);
    names.forEach((n) => (on ? next.add(n) : next.delete(n)));
    return next;
  });
  const free = (query.data ?? []).filter((x) => !x.exists);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <span className="text-muted">{t("Keraklisini belgilang — narx va miqdorni keyingi qadamda yozasiz.")}</span>
        <button className="text-primary hover:underline" onClick={() => toggle(free.map((x) => x.name), true)}>{t("Hammasini belgilash")}</button>
        {picked.size > 0 && <button className="text-muted hover:underline" onClick={() => setPicked(new Set())}>{t("Tozalash")}</button>}
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {groups.map(([cat, items]) => {
          const open = items.filter((x) => !x.exists).map((x) => x.name);
          const all = open.length > 0 && open.every((n) => picked.has(n));
          return (
            <fieldset key={cat} className="rounded-xl border border-line p-3">
              <legend className="px-1 text-sm font-semibold text-navy">
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={all} disabled={!open.length} onChange={(e) => toggle(open, e.target.checked)} />
                  {cat}
                </label>
              </legend>
              {items.map((x) => (
                <label key={x.name} className={`flex items-center gap-2 py-0.5 text-sm ${x.exists ? "text-muted" : ""}`}>
                  <input type="checkbox" disabled={x.exists} checked={x.exists || picked.has(x.name)}
                    onChange={(e) => toggle([x.name], e.target.checked)} />
                  <span className="min-w-0 flex-1 truncate">{x.name}</span>
                  <span className="text-xs text-muted">{x.exists ? t("bor") : x.unit}</span>
                </label>
              ))}
            </fieldset>
          );
        })}
      </div>
      <div className="mt-4">
        <Button disabled={!picked.size} onClick={() => onAdd((query.data ?? []).filter((x) => picked.has(x.name)).map((x) => ({
          ...blank(x.unit, x.category), name: x.name, min: String(x.min_qty),
        })))}>
          {t("Jadvalga o'tkazish ({a})", { a: picked.size })}
        </Button>
      </div>
    </div>
  );
}

function FileImport({ onAdd }: { onAdd: (rows: Row[]) => void }) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const parsed = useMemo(() => parseTable(text), [text]);

  const read = async (f: File) => {
    setError("");
    if (/\.(xlsx|xls)$/i.test(f.name)) {
      setError(t("Excel faylini to'g'ridan-to'g'ri o'qib bo'lmaydi: Excel'da kerakli ustunlarni belgilab nusxa oling (Ctrl+C) va shu yerga qo'ying, yoki “CSV” sifatida saqlang."));
      return;
    }
    if (f.size > 2_000_000) { setError(t("Fayl juda katta (2 MB gacha)")); return; }
    setText(await f.text());
  };
  const sample = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["﻿" + SAMPLE], { type: "text/csv;charset=utf-8" }));
    a.download = "ombor-namuna.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">
        {t("Excel'dan jadvalni nusxa olib qo'ying yoki CSV fayl tanlang. Ustunlar sarlavha bo'yicha o'zi aniqlanadi (Nomi, Kategoriya, Birlik, Miqdor, Tan narxi, Sotuv narxi, Kam qolish). Sarlavha bo'lmasa — shu tartibda. Faqat nomlar ro'yxati ham bo'ladi.")}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" className="flex items-center gap-1" onClick={() => file.current?.click()}>
          <Upload size={16} aria-hidden /> {t("Fayl tanlash")}
        </Button>
        <Button variant="secondary" className="flex items-center gap-1" onClick={sample}>
          <Download size={16} aria-hidden /> {t("Namuna (CSV)")}
        </Button>
        <input ref={file} type="file" accept=".csv,.tsv,.txt,.xlsx,.xls" className="hidden"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) void read(f); e.target.value = ""; }} />
      </div>
      <textarea className={`${inputClass} h-48 font-mono text-xs`} value={text} onChange={(e) => setText(e.target.value)}
        aria-label={t("Jadval matni")} placeholder={"Nomi\tKategoriya\tBirlik\tMiqdor\tTan narxi\nShpris 5 ml\tShpris va igna\tdona\t100\t900"} />
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      <Button disabled={!parsed.length} onClick={() => { onAdd(parsed); setText(""); }}>
        {parsed.length ? t("{a} ta qatorni jadvalga o'tkazish", { a: parsed.length }) : t("Jadvalga o'tkazish")}
      </Button>
    </div>
  );
}

function Grid({ rows, setRows, dupKeys }: { rows: Row[]; setRows: (f: (r: Row[]) => Row[]) => void; dupKeys: Set<string> }) {
  const set = (key: number, f: Field, v: string) => setRows((prev) => {
    const next = prev.map((r) => (r.key === key ? { ...r, [f]: v, note: undefined, bad: false } : r));
    // Oxirgi qatorga yozila boshlasa — yangi bo'sh qator (Enter/Tab bilan to'xtovsiz kiritish)
    const last = next.at(-1)!;
    return last.name.trim() ? [...next, blank(last.unit, last.category)] : next;
  });
  // Excel'dan bir nechta qator nusxa olinib "Nomi" katagiga qo'yilsa — har biri alohida qator
  const paste = (key: number, e: ClipboardEvent<HTMLInputElement>) => {
    const text = e.clipboardData.getData("text");
    if (!/[\n\t]/.test(text.trim())) return;
    e.preventDefault();
    const more = parseTable(text);
    setRows((prev) => {
      const i = prev.findIndex((r) => r.key === key);
      const after = prev.slice(i + 1).filter((r) => r.name.trim());
      return [...prev.slice(0, i), ...more, ...after, blank(more.at(-1)?.unit, more.at(-1)?.category)];
    });
  };
  const cell = "w-full rounded border border-line bg-white px-2 py-1.5 text-sm outline-none focus:border-primary";
  const num = (r: Row, f: Field) => {
    const bad = r[f] !== "" && (!Number.isFinite(parseNum(r[f])) || parseNum(r[f]) < 0);
    return (
      <input className={`${cell} text-right ${bad ? "border-danger" : ""}`} inputMode="decimal" value={r[f]} placeholder="0"
        aria-label={f} onChange={(e) => set(r.key, f, e.target.value)} />
    );
  };

  return (
    <div className="max-h-[55dvh] overflow-auto">
      <datalist id="bulk-units">{UNITS.map((u) => <option key={u} value={u} />)}</datalist>
      <table className="w-full min-w-[820px] border-separate border-spacing-1 text-sm">
        <thead className="sticky top-0 bg-white text-left text-xs text-muted">
          <tr>
            <th className="w-[28%] font-medium">{t("Nomi")} *</th>
            <th className="font-medium">{t("Kategoriya")}</th>
            <th className="w-24 font-medium">{t("Birlik")}</th>
            <th className="w-24 font-medium">{t("Miqdor")}</th>
            <th className="w-28 font-medium">{t("Tan narxi")}</th>
            <th className="w-28 font-medium">{t("Sotuv narxi")}</th>
            <th className="w-24 font-medium">{t("Kam qolish")}</th>
            <th className="w-8" />
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const dup = r.name.trim() && dupKeys.has(r.name.trim().replace(/\s+/g, " ").toLowerCase());
            return [
              <tr key={r.key}>
                <td><input className={`${cell} ${r.bad || dup ? "border-danger" : r.note ? "border-warning" : ""}`} value={r.name}
                  maxLength={120} aria-label={t("Nomi")} placeholder={t("Mahsulot nomi")}
                  onPaste={(e) => paste(r.key, e)} onChange={(e) => set(r.key, "name", e.target.value)} /></td>
                <td><input className={cell} value={r.category} maxLength={80} list="product-categories" aria-label={t("Kategoriya")}
                  onChange={(e) => set(r.key, "category", e.target.value)} /></td>
                <td><input className={cell} value={r.unit} maxLength={20} list="bulk-units" aria-label={t("Birlik")}
                  onChange={(e) => set(r.key, "unit", e.target.value)} /></td>
                <td>{num(r, "qty")}</td>
                <td>{num(r, "cost")}</td>
                <td>{num(r, "sale")}</td>
                <td>{num(r, "min")}</td>
                <td>
                  {(r.name || rows.length > 1) && (
                    <button className="p-1 text-muted hover:text-danger" aria-label={t("O'chirish")}
                      onClick={() => setRows((prev) => (prev.length > 1 ? prev.filter((x) => x.key !== r.key) : [blank()]))}>
                      <Trash2 size={16} />
                    </button>
                  )}
                </td>
              </tr>,
              (r.note || dup) && (
                <tr key={`${r.key}-note`}>
                  <td colSpan={8} className={`px-1 pb-1 text-xs ${r.bad || dup ? "text-danger" : "text-warning"}`}>
                    {dup ? t("Ro'yxatda takrorlangan") : t(r.note!)}
                  </td>
                </tr>
              ),
            ];
          })}
        </tbody>
      </table>
      <button className="mt-2 flex items-center gap-1 text-sm text-primary hover:underline"
        onClick={() => setRows((prev) => [...prev, blank(prev.at(-1)?.unit, prev.at(-1)?.category)])}>
        <Plus size={14} aria-hidden /> {t("Qator qo'shish")}
      </button>
      <p className="mt-1 flex items-center gap-1 text-xs text-muted">
        <Check size={12} aria-hidden /> {t("Maslahat: Excel'dan bir nechta qatorni nusxa olib, “Nomi” katagiga qo'ysangiz — hammasi qatorlarga tushadi.")}
      </p>
    </div>
  );
}
