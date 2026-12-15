import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, json, loginWithPassword } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { Modal } from "./Modal";
import { Button, ErrorNote, inputClass } from "./ui";
import { PasswordField } from "./PasswordField";

import { t } from "../i18n";
export function ChangePasswordForm({ forced = false }: { forced?: boolean }) {
  const { me, signIn, signOut } = useAuth();
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [done, setDone] = useState(false);
  const mismatch = repeat !== "" && repeat !== newPassword;
  // Direktor qo'ygan parol Super Admin'ga ko'rinadi (sql/097, egasi qarori)
  const isOwner = !me?.user.is_superadmin && (me?.memberships ?? []).some((m) => m.role === "owner");

  const change = useMutation({
    mutationFn: async () => {
      const phone = me?.user.phone ?? "";
      await api("/auth/password", json("POST", { old_password: oldPassword || null, new_password: newPassword }));
      // Parol o'zgarsa, barcha sessiyalar yopiladi. Shu qurilma yangi parol bilan darhol qayta kiradi;
      // bo'lmasa (Super Admin — Telegram kodi kerak) kirish sahifasi ochiladi
      const r = me?.user.is_superadmin ? null : await loginWithPassword(phone, newPassword).catch(() => null);
      if (r && "access_token" in r) {
        await signIn(r);
        setDone(true);
      } else {
        await signOut();
      }
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (newPassword === repeat) change.mutate();
  };

  if (done) {
    return (
      <p role="status" className="rounded-lg bg-success/10 px-3 py-3 text-sm text-success">
        {t("Parol o'zgartirildi. Boshqa qurilmalardagi kirishlar yopildi.")}
      </p>
    );
  }

  return (
    <form onSubmit={submit} className="space-y-3 text-left">
      <label className="block text-sm">
        {forced ? t("Sizga berilgan parol") : t("Hozirgi parol")}
        <PasswordField
          className={inputClass}
          autoComplete="current-password"
          required={forced}
          value={oldPassword}
          onChange={(e) => setOldPassword(e.target.value)}
        />
        {!forced && (
          <span className="mt-1 block text-xs text-muted">{t("Hali parol qo'ymagan bo'lsangiz, bo'sh qoldiring.")}</span>
        )}
      </label>
      <label className="block text-sm">
        {t("Yangi parol")}
        <PasswordField
          className={inputClass}
          autoComplete="new-password"
          required
          minLength={8}
          value={newPassword}
          onChange={(e) => setNewPassword(e.target.value)}
        />
        <span className="mt-1 block text-xs text-muted">{t("Kamida 8 belgi, harf va raqam bilan.")}</span>
      </label>
      <label className="block text-sm">
        {t("Yangi parolni takrorlang")}
        <PasswordField className={inputClass} autoComplete="new-password" required value={repeat}
          onChange={(e) => setRepeat(e.target.value)} />
        {mismatch && <span className="mt-1 block text-xs text-danger">{t("Yangi parollar bir xil emas")}</span>}
        {isOwner && <span className="mt-1 block text-xs text-warning">{t("Diqqat: parolingiz platforma administratoriga (Super Admin) ko'rinadi. Boshqa joylarda ishlatadigan parolingizni qo'ymang.")}</span>}
      </label>
      {change.error && <ErrorNote error={change.error} />}
      <Button type="submit" disabled={change.isPending || newPassword !== repeat || !newPassword} className="w-full">
        {me?.user.is_superadmin ? t("Saqlash va qayta kirish") : t("Parolni o'zgartirish")}
      </Button>
    </form>
  );
}

/** O'z parolini o'zgartirish */
export function ChangePasswordDialog({ onClose }: { onClose: () => void }) {
  return (
    <Modal title={t("Parolni o'zgartirish")} onClose={onClose}>
      <ChangePasswordForm />
    </Modal>
  );
}
