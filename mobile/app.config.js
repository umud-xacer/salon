// app.json ustiga: Firebase (FCM) fayli faqat mavjud bo'lsa ulanadi — public repoga yuklanmaydi.
// EAS build'da: `eas env:create --name GOOGLE_SERVICES_JSON --type file` (production/preview) — fayl yo'li shu yerga keladi.
// Lokal: mobile/google-services.json (.gitignore'da).
const fs = require('fs');
const path = require('path');

module.exports = ({ config }) => {
  const file = process.env.GOOGLE_SERVICES_JSON
    || (fs.existsSync(path.join(__dirname, 'google-services.json')) ? './google-services.json' : null);
  if (!file) return config;
  return { ...config, android: { ...config.android, googleServicesFile: file } };
};
