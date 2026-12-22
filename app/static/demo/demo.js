// Demo page: <mrz-scanner> does the capturing; this file renders its results and
// switches the page language, which the scanner follows on its own.

const TEXTS = {
  en: {
    demo: "demo", language: "Language", frameless: "Frameless",
    privacy: "Images are processed in memory and never stored. Only the decoded data is returned.",
    copy: "Copy JSON", clear: "Clear", apiDocs: "API docs",
    valid: "VALID", failed: "CHECK FAILED", checkFailed: "check digit", composite: "Composite check",
    corrected: "Corrected OCR errors:", ms: "ms", age: "Age", years: "y.", expiry: "Validity", expired: "expired {n} days ago", validFor: "valid for {n} more days", truncated: "The name did not fit into the MRZ and is cut off", visual: "Printed fields (OCR, no check digit)", place_of_birth: "Place of birth", issue_date: "Date of issue", authority: "Issuing authority", confidence: "confidence",
    fields: {
      document_code: "Document type", issuing_country: "Issuing country", document_number: "Document number",
      surname: "Surname", given_names: "Given names", nationality: "Nationality", birth_date: "Date of birth",
      sex: "Sex", expiry_date: "Date of expiry", personal_number: "Personal number",
      optional_data: "Optional data", optional_data_1: "Optional data 1", optional_data_2: "Optional data 2",
    },
  },
  ru: {
    demo: "демо", language: "Язык", frameless: "Без рамки",
    privacy: "Изображения обрабатываются в памяти и нигде не сохраняются. Возвращаются только распознанные данные.",
    copy: "Скопировать JSON", clear: "Очистить", apiDocs: "Документация API",
    valid: "ВЕРНО", failed: "ОШИБКА ПРОВЕРКИ", checkFailed: "контрольная цифра", composite: "Общая контрольная цифра",
    corrected: "Исправлены ошибки OCR:", ms: "мс", age: "Возраст", years: "лет", expiry: "Срок действия", expired: "истёк {n} дн. назад", validFor: "действует ещё {n} дн.", truncated: "Имя не поместилось в MRZ и обрезано", visual: "Поля со страницы (OCR, без контрольных цифр)", place_of_birth: "Место рождения", issue_date: "Дата выдачи", authority: "Орган выдачи", confidence: "уверенность",
    fields: {
      document_code: "Тип документа", issuing_country: "Страна выдачи", document_number: "Номер документа",
      surname: "Фамилия", given_names: "Имя", nationality: "Гражданство", birth_date: "Дата рождения",
      sex: "Пол", expiry_date: "Действителен до", personal_number: "Личный номер",
      optional_data: "Доп. данные", optional_data_1: "Доп. данные 1", optional_data_2: "Доп. данные 2",
    },
  },
  tr: {
    demo: "demo", language: "Dil", frameless: "Çerçevesiz",
    privacy: "Görseller bellekte işlenir ve hiçbir yerde saklanmaz. Yalnızca okunan veriler döndürülür.",
    copy: "JSON'u kopyala", clear: "Temizle", apiDocs: "API belgeleri",
    valid: "GEÇERLİ", failed: "KONTROL BAŞARISIZ", checkFailed: "kontrol hanesi", composite: "Bileşik kontrol",
    corrected: "Düzeltilen OCR hataları:", ms: "ms", age: "Yaş", years: "yaş", expiry: "Geçerlilik", expired: "süresi {n} gün önce doldu", validFor: "{n} gün daha geçerli", truncated: "Ad MRZ alanına sığmadı ve kesildi", visual: "Basılı alanlar (OCR, kontrol hanesi yok)", place_of_birth: "Doğum yeri", issue_date: "Veriliş tarihi", authority: "Veren makam", confidence: "güven",
    fields: {
      document_code: "Belge türü", issuing_country: "Veren ülke", document_number: "Belge numarası",
      surname: "Soyadı", given_names: "Adı", nationality: "Uyruğu", birth_date: "Doğum tarihi",
      sex: "Cinsiyet", expiry_date: "Geçerlilik tarihi", personal_number: "Kişisel numara",
      optional_data: "Ek veri", optional_data_1: "Ek veri 1", optional_data_2: "Ek veri 2",
    },
  },
  ar: {
    demo: "تجريبي", language: "اللغة", frameless: "بلا إطار",
    privacy: "تُعالَج الصور في الذاكرة ولا تُحفَظ أبدًا. تُعاد البيانات المقروءة فقط.",
    copy: "نسخ JSON", clear: "محو", apiDocs: "توثيق API",
    valid: "صالح", failed: "فشل التحقق", checkFailed: "رقم التحقق", composite: "رقم التحقق المركّب",
    corrected: "أخطاء OCR المصحَّحة:", ms: "ملّي ث", age: "العمر", years: "سنة", expiry: "الصلاحية", expired: "انتهت قبل {n} يومًا", validFor: "صالح لمدة {n} يومًا أخرى", truncated: "الاسم لم يتّسع في MRZ وتم اقتطاعه", visual: "الحقول المطبوعة (OCR، بلا رقم تحقق)", place_of_birth: "مكان الميلاد", issue_date: "تاريخ الإصدار", authority: "جهة الإصدار", confidence: "الثقة",
    fields: {
      document_code: "نوع المستند", issuing_country: "الدولة المُصدِرة", document_number: "رقم المستند",
      surname: "اسم العائلة", given_names: "الاسم الأول", nationality: "الجنسية", birth_date: "تاريخ الميلاد",
      sex: "الجنس", expiry_date: "تاريخ الانتهاء", personal_number: "الرقم الشخصي",
      optional_data: "بيانات إضافية", optional_data_1: "بيانات إضافية 1", optional_data_2: "بيانات إضافية 2",
    },
  },
};

// [field, key in `checks` that covers it]
const FIELDS = [
  ["document_code"], ["issuing_country"], ["document_number", "document_number"], ["surname"],
  ["given_names"], ["nationality"], ["birth_date", "birth_date"], ["sex"],
  ["expiry_date", "expiry_date"], ["personal_number", "personal_number"],
  ["optional_data"], ["optional_data_1"], ["optional_data_2"],
];

const $ = (id) => document.getElementById(id);
const scanner = $("scanner");
let last = null;
let t = TEXTS.en;

function row(label, value, check, note) {
  const tr = document.createElement("tr");
  const th = document.createElement("th");
  th.textContent = label;
  const td = document.createElement("td");
  if (value !== undefined) {
    td.textContent = value === null || value === "" ? "—" : value;
    td.dir = "ltr";                       // MRZ values are Latin script
  }
  if (typeof check === "boolean") {
    const mark = document.createElement("span");
    mark.className = "check " + (check ? "ok" : "bad");
    mark.textContent = check ? "✓" : `✗ ${t.checkFailed}`;
    td.append(mark);
  }
  if (note) {
    const small = document.createElement("span");
    small.className = "note";
    small.textContent = note;
    td.append(small);
  }
  tr.append(th, td);
  return tr;
}

function heading(text, cls = "") {
  const tr = document.createElement("tr");
  const th = document.createElement("th");
  th.colSpan = 2;
  th.className = `section ${cls}`.trim();
  th.textContent = text;
  tr.append(th);
  return tr;
}

function show(data) {
  last = data;
  $("result").hidden = false;
  $("badge").textContent = data.valid ? t.valid : t.failed;
  $("badge").className = "badge " + (data.valid ? "ok" : "warn");
  $("format").textContent = data.format;
  $("time").textContent = data.meta ? `${data.meta.elapsed_ms} ${t.ms}` : "";

  const rows = [];
  const d = data.derived || {};
  for (const [key, check] of FIELDS) {
    if (!(key in data.fields)) continue;
    if (data.fields[key] === "" && !check) continue;
    // Country names come from `derived`; the codes are what the MRZ says.
    const name = { issuing_country: d.issuing_country_name, nationality: d.nationality_name }[key];
    rows.push(row(t.fields[key], data.fields[key], check ? data.checks[check] ?? undefined : undefined, name));
  }
  if (typeof data.checks.composite === "boolean") rows.push(row(t.composite, undefined, data.checks.composite));
  if (d.age !== null && d.age !== undefined) rows.push(row(t.age, `${d.age} ${t.years}`));
  if (typeof d.days_until_expiry === "number") {
    const n = Math.abs(d.days_until_expiry);
    rows.push(row(t.expiry, (d.expired ? t.expired : t.validFor).replace("{n}", n)));
  }
  if (d.names_truncated) rows.push(heading(t.truncated, "warn"));
  if (data.visual) {
    const found = ["place_of_birth", "issue_date", "authority"].filter((k) => data.visual[k]);
    if (found.length) rows.push(heading(t.visual));
    for (const k of found) {
      const f = data.visual[k];
      rows.push(row(t[k], f.value, undefined, `${t.confidence} ${Math.round(f.confidence * 100)}%`));
    }
  }
  $("fields").replaceChildren(...rows);

  $("lines").textContent = data.lines.join("\n");
  const fixes = data.corrections.map((c) => `${c.field} ${c.original} → ${c.corrected}`);
  $("corrections").hidden = !fixes.length;
  $("corrections").textContent = fixes.length ? `${t.corrected} ${fixes.join(", ")}` : "";
}

function setLanguage(lang) {
  if (!(lang in TEXTS)) lang = "en";
  t = TEXTS[lang];
  // The scanner watches <html lang> and switches its own texts and direction.
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  $("lang").value = lang;
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t[el.dataset.i18n];
  if (last) show(last);
  const url = new URL(location.href);
  if (lang === "en") url.searchParams.delete("lang"); else url.searchParams.set("lang", lang);
  history.replaceState(null, "", url);
}

$("lang").addEventListener("change", (e) => setLanguage(e.target.value));

function setFrameless(on) {
  scanner.toggleAttribute("frameless", on);
  $("frameless").checked = on;
  const url = new URL(location.href);
  if (on) url.searchParams.set("frameless", "1"); else url.searchParams.delete("frameless");
  history.replaceState(null, "", url);
}
$("frameless").addEventListener("change", (e) => setFrameless(e.target.checked));
scanner.addEventListener("mrz-result", (e) => show(e.detail));

$("copy").addEventListener("click", () => {
  if (last) navigator.clipboard.writeText(JSON.stringify(last, null, 2)).catch(() => {});
});

$("clear").addEventListener("click", () => {
  last = null;
  $("result").hidden = true;
  $("fields").replaceChildren();
  $("lines").textContent = "";
  scanner.reset();
});

setFrameless(new URL(location.href).searchParams.has("frameless"));
setLanguage(new URL(location.href).searchParams.get("lang") || "en");
