// Summa maydoni: yozilayotganda minglar ajratiladi ("50 000"), tashqariga son beradi
import { inputClass } from "../../components/ui";

export function MoneyInput({ label, value, onChange, max }: {
  label: string;
  value: number;
  onChange: (value: number) => void;
  max?: number;
}) {
  const over = max !== undefined && value > max;
  return (
    <label className="block text-sm">{label}
      <input className={`${inputClass} tabular-nums ${over ? "!border-danger" : ""}`} inputMode="numeric" placeholder="0"
        value={value ? value.toLocaleString("ru-RU").replace(/[,  ]/g, " ") : ""}
        onChange={(e) => onChange(Number(e.target.value.replace(/\D/g, "").slice(0, 12)))} />
    </label>
  );
}
