// <mrz-scanner>: an embeddable MRZ scanner.
//
// Shows the camera with a document-shaped guide frame, crops each frame to the guide,
// sends it to the recognition endpoint and reports the result as DOM events.
// Frames live only in memory until they are sent; nothing is stored.
//
//   <script type="module" src="https://mrz.example.com/widget/mrz-scanner.js"></script>
//   <mrz-scanner endpoint="/api/mrz/recognize"></mrz-scanner>
//
// Attributes
//   endpoint         URL that accepts multipart `file` and answers like
//                    POST /api/v1/mrz/recognize. Default: this service's own API.
//   document         "passport" or "id"; when set, the type switch is hidden.
//   auto-scan        start auto-scanning as soon as the camera is on.
//   autostart        start the camera when the element is attached.
//   stop-on-result   release the camera after a result whose check digits all match.
//   no-upload        hide the "Upload image" button.
//   frameless        the viewfinder takes the shape of the document and is the whole
//                    widget: no margins, everything outside the MRZ band is slightly
//                    dimmed and the controls float over the video.
//   credentials      fetch credentials mode: "same-origin" (default), "include", "omit".
//   max-attempts     auto-scan attempts before giving up (default 30).
//   lang             UI language. Without it the nearest ancestor's `lang` (usually
//                    <html lang>) is used; English if that language is not available.
//                    Arabic switches the controls to right-to-left.
//
// Properties
//   headers          object, or (async) function returning one, sent with every request
//                    (e.g. a CSRF token).
//   texts            object overriding any UI string (see LOCALES.en); merged over the
//                    strings of the current language.
//   language         read-only: the language in use ("en", "ru", "tr", "ar").
//
// Methods
//   start(), stop(), scan(), scanFile(file), reset()
//
// Events (bubbling and composed)
//   mrz-result       detail: the API response (fields, checks, valid, ...).
//   mrz-error        detail: { status, error, message }.
//   mrz-camera       detail: { state: "started" | "stopped" | "error", error? }.
//
// Styling
//   CSS custom properties: --mrz-accent, --mrz-ok, --mrz-warn, --mrz-error, --mrz-text,
//   --mrz-muted, --mrz-surface, --mrz-border, --mrz-radius, --mrz-aspect-ratio.
//   Parts: viewfinder, guide, band, controls, button, status.
//   In frameless mode --mrz-radius defaults to 0 and --mrz-dim sets the dimming
//   outside the MRZ band (default rgba(5, 6, 10, .42)).

const DEFAULT_ENDPOINT = new URL("../api/v1/mrz/recognize", import.meta.url).toString();

const MODES = {
  passport: {
    ar: 125 / 88, band: "23%",
    sample: "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<\nL898902C36UTO7408122F1204159ZE184226B<<<<<10",
  },
  id: {
    ar: 85.6 / 54, band: "40%",
    sample: "I<UTOD231458907<<<<<<<<<<<<<<<\n7408122F1204159UTO<<<<<<<<<<<6\nERIKSSON<<ANNA<MARIA<<<<<<<<<<",
  },
};

// UI strings. The language is taken from the nearest `lang` attribute (the element
// itself, an ancestor or <html>); unknown languages fall back to English.
export const LOCALES = {
  en: {
    passport: "Passport",
    id: "ID card (back)",
    documentType: "Document type",
    hint: "Fit the document into the frame with the machine-readable lines in the highlighted band",
    band: "Align the MRZ lines here",
    startCamera: "Start camera",
    dropHere: "or drop an image here",
    scan: "Scan",
    autoScan: "Auto-scan",
    upload: "Upload image",
    cameraReady: "Camera ready",
    recognizing: "Recognizing…",
    waitingCamera: "Waiting for the camera…",
    attempt: "Auto-scan: attempt {i} of {n}…",
    autoStopped: "Auto-scan stopped. Adjust the document and try again.",
    allMatch: "All check digits match",
    someFail: "Read, but some check digits do not match: verify the fields",
    notFound: "No MRZ found.",
    noCameraApi: "Camera is not available here (it needs HTTPS or localhost). Upload an image instead.",
    cameraDenied: "Camera access was denied. Allow it in the browser, or upload an image.",
    cameraMissing: "No camera found on this device. Upload an image instead.",
    cameraBusy: "The camera is busy in another app. Close it and try again.",
    cameraFailed: "Cannot start the camera: {message}",
    startFirst: "Start the camera first",
    notImage: "Please choose an image file",
    networkError: "Network error: {message}",
    requestFailed: "Request failed (HTTP {status})",
    tips: [
      "Move closer so the MRZ fills the highlighted band",
      "Tilt the document slightly to remove glare",
      "Hold the camera parallel to the document",
      "Make sure the lines are in focus and well lit",
    ],
    errors: {
      empty_image: "The file is empty",
      bad_image: "Cannot read the image",
      bad_base64: "Invalid image data",
      too_large: "The image is too large",
      validation_error: "Invalid request",
      tesseract_unavailable: "Recognition is unavailable, please try again later",
      upstream_unavailable: "Recognition is unavailable, please try again later",
      rate_limited: "Too many attempts, please wait a moment",
      unauthorized: "Please sign in first",
    },
  },
  ru: {
    passport: "Паспорт",
    id: "ID-карта (оборот)",
    documentType: "Тип документа",
    hint: "Поместите документ в рамку так, чтобы машиночитаемые строки попали в выделенную полосу",
    band: "Совместите строки MRZ здесь",
    startCamera: "Включить камеру",
    dropHere: "или перетащите изображение сюда",
    scan: "Сканировать",
    autoScan: "Автоскан",
    upload: "Загрузить фото",
    cameraReady: "Камера готова",
    recognizing: "Распознаём…",
    waitingCamera: "Ждём камеру…",
    attempt: "Автоскан: попытка {i} из {n}…",
    autoStopped: "Автоскан остановлен. Поправьте документ и попробуйте ещё раз.",
    allMatch: "Все контрольные цифры сошлись",
    someFail: "Прочитано, но часть контрольных цифр не сошлась: проверьте поля",
    notFound: "MRZ не найдена.",
    noCameraApi: "Камера здесь недоступна (нужен HTTPS или localhost). Загрузите изображение.",
    cameraDenied: "Доступ к камере запрещён. Разрешите его в браузере или загрузите изображение.",
    cameraMissing: "Камера не найдена. Загрузите изображение.",
    cameraBusy: "Камера занята другим приложением. Закройте его и попробуйте ещё раз.",
    cameraFailed: "Не удалось включить камеру: {message}",
    startFirst: "Сначала включите камеру",
    notImage: "Выберите файл изображения",
    networkError: "Ошибка сети: {message}",
    requestFailed: "Ошибка запроса (HTTP {status})",
    tips: [
      "Поднесите ближе, чтобы MRZ заполнила выделенную полосу",
      "Слегка наклоните документ, чтобы убрать блики",
      "Держите камеру параллельно документу",
      "Проверьте, что строки в фокусе и хорошо освещены",
    ],
    errors: {
      empty_image: "Файл пустой",
      bad_image: "Не удалось прочитать изображение",
      bad_base64: "Некорректные данные изображения",
      too_large: "Изображение слишком большое",
      validation_error: "Некорректный запрос",
      tesseract_unavailable: "Распознавание недоступно, попробуйте позже",
      upstream_unavailable: "Распознавание недоступно, попробуйте позже",
      rate_limited: "Слишком много попыток, подождите немного",
      unauthorized: "Сначала войдите в систему",
    },
  },
  tr: {
    passport: "Pasaport",
    id: "Kimlik kartı (arka yüz)",
    documentType: "Belge türü",
    hint: "Belgeyi çerçeveye yerleştirin; makinece okunabilir satırlar vurgulanan şeride gelsin",
    band: "MRZ satırlarını buraya hizalayın",
    startCamera: "Kamerayı başlat",
    dropHere: "veya bir görseli buraya bırakın",
    scan: "Tara",
    autoScan: "Otomatik tarama",
    upload: "Görsel yükle",
    cameraReady: "Kamera hazır",
    recognizing: "Okunuyor…",
    waitingCamera: "Kamera bekleniyor…",
    attempt: "Otomatik tarama: deneme {i}/{n}…",
    autoStopped: "Otomatik tarama durdu. Belgeyi düzeltip tekrar deneyin.",
    allMatch: "Tüm kontrol haneleri eşleşiyor",
    someFail: "Okundu, ancak bazı kontrol haneleri eşleşmiyor: alanları kontrol edin",
    notFound: "MRZ bulunamadı.",
    noCameraApi: "Kamera burada kullanılamıyor (HTTPS veya localhost gerekir). Bunun yerine bir görsel yükleyin.",
    cameraDenied: "Kamera erişimi reddedildi. Tarayıcıda izin verin veya bir görsel yükleyin.",
    cameraMissing: "Bu cihazda kamera bulunamadı. Bunun yerine bir görsel yükleyin.",
    cameraBusy: "Kamera başka bir uygulama tarafından kullanılıyor. Uygulamayı kapatıp tekrar deneyin.",
    cameraFailed: "Kamera başlatılamadı: {message}",
    startFirst: "Önce kamerayı başlatın",
    notImage: "Lütfen bir görsel dosyası seçin",
    networkError: "Ağ hatası: {message}",
    requestFailed: "İstek başarısız oldu (HTTP {status})",
    tips: [
      "MRZ vurgulanan şeridi dolduracak kadar yaklaşın",
      "Parlamayı gidermek için belgeyi hafifçe eğin",
      "Kamerayı belgeye paralel tutun",
      "Satırların net ve iyi aydınlatılmış olduğundan emin olun",
    ],
    errors: {
      empty_image: "Dosya boş",
      bad_image: "Görsel okunamadı",
      bad_base64: "Geçersiz görsel verisi",
      too_large: "Görsel çok büyük",
      validation_error: "Geçersiz istek",
      tesseract_unavailable: "Tanıma şu anda kullanılamıyor, lütfen daha sonra tekrar deneyin",
      upstream_unavailable: "Tanıma şu anda kullanılamıyor, lütfen daha sonra tekrar deneyin",
      rate_limited: "Çok fazla deneme, lütfen biraz bekleyin",
      unauthorized: "Lütfen önce giriş yapın",
    },
  },
  ar: {
    passport: "جواز السفر",
    id: "بطاقة الهوية (الوجه الخلفي)",
    documentType: "نوع المستند",
    hint: "ضع المستند داخل الإطار بحيث تقع الأسطر المقروءة آليًا في الشريط المميَّز",
    band: "حاذِ أسطر MRZ هنا",
    startCamera: "تشغيل الكاميرا",
    dropHere: "أو أفلِت صورة هنا",
    scan: "مسح ضوئي",
    autoScan: "مسح تلقائي",
    upload: "تحميل صورة",
    cameraReady: "الكاميرا جاهزة",
    recognizing: "جارٍ التعرّف…",
    waitingCamera: "بانتظار الكاميرا…",
    attempt: "المسح التلقائي: المحاولة {i} من {n}…",
    autoStopped: "توقّف المسح التلقائي. عدّل وضع المستند وحاول مرة أخرى.",
    allMatch: "جميع أرقام التحقق مطابقة",
    someFail: "تمت القراءة، لكن بعض أرقام التحقق غير مطابقة: راجِع الحقول",
    notFound: "لم يتم العثور على MRZ.",
    noCameraApi: "الكاميرا غير متاحة هنا (تتطلب HTTPS أو localhost). حمّل صورة بدلًا من ذلك.",
    cameraDenied: "تم رفض الوصول إلى الكاميرا. اسمح به في المتصفح أو حمّل صورة.",
    cameraMissing: "لم يتم العثور على كاميرا في هذا الجهاز. حمّل صورة بدلًا من ذلك.",
    cameraBusy: "الكاميرا مستخدمة من تطبيق آخر. أغلقه وحاول مرة أخرى.",
    cameraFailed: "تعذّر تشغيل الكاميرا: {message}",
    startFirst: "شغّل الكاميرا أولًا",
    notImage: "يُرجى اختيار ملف صورة",
    networkError: "خطأ في الشبكة: {message}",
    requestFailed: "فشل الطلب (HTTP {status})",
    tips: [
      "اقترب حتى يملأ MRZ الشريط المميَّز",
      "أمِل المستند قليلًا لإزالة الانعكاس",
      "أمسك الكاميرا موازية للمستند",
      "تأكّد من أن الأسطر واضحة وجيدة الإضاءة",
    ],
    errors: {
      empty_image: "الملف فارغ",
      bad_image: "تعذّرت قراءة الصورة",
      bad_base64: "بيانات الصورة غير صالحة",
      too_large: "الصورة كبيرة جدًا",
      validation_error: "طلب غير صالح",
      tesseract_unavailable: "التعرّف غير متاح حاليًا، يُرجى المحاولة لاحقًا",
      upstream_unavailable: "التعرّف غير متاح حاليًا، يُرجى المحاولة لاحقًا",
      rate_limited: "محاولات كثيرة جدًا، يُرجى الانتظار قليلًا",
      unauthorized: "يُرجى تسجيل الدخول أولًا",
    },
  },
};

const RTL = new Set(["ar"]);

export const DEFAULT_TEXTS = LOCALES.en;

const MAX_SIDE = 2000;
const AUTO_PAUSE_MS = 350;

const CSS = `
:host {
  --mrz-accent: #4f8cff;
  --mrz-ok: #2fbf71;
  --mrz-warn: #ffd666;
  --mrz-error: #ef5350;
  --mrz-text: inherit;
  --mrz-muted: color-mix(in srgb, currentColor 62%, transparent);
  --mrz-surface: color-mix(in srgb, currentColor 8%, transparent);
  --mrz-border: color-mix(in srgb, currentColor 22%, transparent);
  --mrz-radius: 14px;
  display: block;
  color: var(--mrz-text);
  font: inherit;
}
:host([hidden]) { display: none; }
* { box-sizing: border-box; }

button, .file > span {
  font: inherit;
  color: inherit;
  background: var(--mrz-surface);
  border: 1px solid var(--mrz-border);
  border-radius: 10px;
  padding: 9px 16px;
  cursor: pointer;
}
button:disabled { opacity: .45; cursor: default; }
button.primary { background: var(--mrz-accent); border-color: var(--mrz-accent); color: #fff; font-weight: 600; }
button:focus-visible, .file input:focus-visible + span, input[type=checkbox]:focus-visible {
  outline: 2px solid var(--mrz-accent); outline-offset: 2px;
}

.modes { display: inline-flex; background: var(--mrz-surface); border: 1px solid var(--mrz-border);
  border-radius: 10px; padding: 3px; margin-bottom: 10px; }
.modes[hidden] { display: none; }
.modes button { border: 0; background: transparent; padding: 6px 14px; border-radius: 8px; color: var(--mrz-muted); }
.modes button[aria-checked="true"] { background: var(--mrz-border); color: inherit; }

.root { --ar: 1.42; --band: 23%; }
.viewfinder {
  position: relative;
  aspect-ratio: var(--mrz-aspect-ratio, 4 / 3);
  background: #05060a;
  border-radius: var(--mrz-radius);
  overflow: hidden;
  container-type: size;
  user-select: none;
  -webkit-user-select: none;
}
@media (orientation: portrait) and (max-width: 820px) {
  .viewfinder { aspect-ratio: var(--mrz-aspect-ratio, 3 / 4); }
}
.viewfinder.drag { outline: 2px dashed var(--mrz-accent); outline-offset: -8px; }

video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }

.guide {
  direction: ltr;
  position: absolute; left: 50%; top: 50%;
  transform: translate(-50%, -50%);
  width: min(88cqw, 74cqh * var(--ar));
  aspect-ratio: var(--ar);
  border-radius: 12px;
  box-shadow: 0 0 0 200vmax rgba(5, 6, 10, .58);
  border: 1.5px solid rgba(255, 255, 255, .55);
  transition: border-color .2s;
  pointer-events: none;
}
.viewfinder.ok .guide { border-color: var(--mrz-ok); }
.viewfinder.busy .guide { border-color: var(--mrz-accent); }

.corner { position: absolute; width: 26px; height: 26px; border: 4px solid #fff; }
.corner.tl { left: -3px; top: -3px; border-right: 0; border-bottom: 0; border-top-left-radius: 12px; }
.corner.tr { right: -3px; top: -3px; border-left: 0; border-bottom: 0; border-top-right-radius: 12px; }
.corner.bl { left: -3px; bottom: -3px; border-right: 0; border-top: 0; border-bottom-left-radius: 12px; }
.corner.br { right: -3px; bottom: -3px; border-left: 0; border-top: 0; border-bottom-right-radius: 12px; }
.viewfinder.ok .corner { border-color: var(--mrz-ok); }

.sketch { position: absolute; inset: 7% 5% calc(var(--band) + 7%) 5%; display: flex; gap: 5%; opacity: .22; }
.sketch .photo { width: 27%; border-radius: 6px; border: 1.5px dashed #fff; }
.viewfinder[data-mode="id"] .sketch .photo { display: none; }
.lines { flex: 1; display: flex; flex-direction: column; justify-content: space-around; }
.lines i { display: block; height: 7%; min-height: 3px; background: #fff; border-radius: 3px; }
.lines i:nth-child(2) { width: 70%; }
.lines i:nth-child(3) { width: 85%; }
.lines i:nth-child(4) { width: 55%; }

.band {
  position: absolute; left: 3%; right: 3%; bottom: 5%;
  height: var(--band);
  border: 2px dashed color-mix(in srgb, var(--mrz-warn) 90%, transparent);
  border-radius: 8px;
  background: color-mix(in srgb, var(--mrz-warn) 8%, transparent);
  display: flex; align-items: center; justify-content: center;
  overflow: hidden;
}
.viewfinder.ok .band { border-color: var(--mrz-ok); }
.sample {
  position: absolute; inset: 0; padding: 0 4%;
  display: flex; align-items: center;
  font: 600 clamp(7px, 2.4cqw, 15px)/1.5 ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace;
  letter-spacing: .08em; color: rgba(255, 255, 255, .18); white-space: pre;
}
.band-label {
  position: relative;
  font-size: clamp(10px, 2.2cqw, 13px); font-weight: 600;
  color: var(--mrz-warn); background: rgba(5, 6, 10, .65);
  padding: 2px 8px; border-radius: 6px;
}
.viewfinder.live .sketch, .viewfinder.live .sample { display: none; }
.viewfinder.live .band { overflow: visible; align-items: flex-start; }
.viewfinder.live .band-label { transform: translateY(-55%); }

.hint {
  position: absolute; left: 0; right: 0; top: 0; margin: 0; padding: 10px 14px;
  text-align: center; font-size: 13px; color: #fff; text-shadow: 0 1px 3px #000;
}
.hint.warn { color: var(--mrz-warn); }

.idle { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; }
.idle[hidden] { display: none; }
.idle-panel {
  display: flex; flex-direction: column; align-items: center; gap: 6px;
  padding: 16px 22px 10px; border-radius: 12px;
  background: rgba(15, 17, 21, .88); border: 1px solid #2a2f3a;
  color: #9aa1b2; font-size: 13px;
}
.idle-panel p { margin: 0; }

.flash { position: absolute; inset: 0; background: #fff; opacity: 0; pointer-events: none; transition: opacity .25s; }
.flash.on { opacity: .35; transition: none; }

.controls { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-top: 12px; }
.controls .primary { min-width: 110px; }
.toggle { display: inline-flex; align-items: center; gap: 6px; color: var(--mrz-muted); cursor: pointer; }
.file { position: relative; }
.file[hidden] { display: none; }
.file input { position: absolute; opacity: 0; width: 1px; height: 1px; }
.file > span { display: inline-flex; align-items: center; gap: 6px; }
.ico { display: none; width: 20px; height: 20px; flex: none; }
.root[dir="rtl"] .toggle input { margin: 0; }
.status { min-height: 1.45em; margin: 10px 2px 0; color: var(--mrz-muted); font-size: 13px; }
.status.error { color: var(--mrz-error); }

/* ---------- frameless: the viewfinder is the whole widget ---------- */
:host([frameless]) { --mrz-radius: 0px; --mrz-dim: rgba(5, 6, 10, .42); }
:host([frameless]) .root {
  --glass: rgba(14, 16, 24, .46);
  --glass-line: rgba(255, 255, 255, .18);
  position: relative; color: #fff; font-size: 13px;
  container-type: inline-size;
}
:host([frameless]) .viewfinder { aspect-ratio: var(--mrz-aspect-ratio, var(--ar)); }
:host([frameless]) .guide {
  left: 0; top: 0; transform: none; width: 100%; height: 100%; aspect-ratio: auto;
  border: 0; border-radius: 0; box-shadow: none; transition: box-shadow .25s;
}
:host([frameless]) .viewfinder.ok .guide {
  box-shadow: inset 0 0 0 3px var(--mrz-ok), inset 0 0 56px color-mix(in srgb, var(--mrz-ok) 40%, transparent);
}
:host([frameless]) .corner { display: none; }
:host([frameless]) .sketch { inset: 60px 5% calc(var(--band) + 10%) 5%; }
/* The MRZ band is the only clear window; the rest of the frame is dimmed. */
:host([frameless]) .band {
  background: transparent; border-style: solid; border-width: 1.5px; border-radius: 10px;
  border-color: color-mix(in srgb, var(--mrz-warn) 85%, transparent);
  box-shadow: 0 0 0 200vmax var(--mrz-dim);
  transition: border-color .2s;
}
:host([frameless]) .viewfinder.busy .band { border-color: var(--mrz-accent); }
:host([frameless]) .viewfinder.ok .band { border-color: var(--mrz-ok); }
:host([frameless]) .viewfinder.live .band { justify-content: flex-start; padding: 0 10px; }
/* The guide stays left-to-right, but the label keeps clear of the shutter on the other side. */
:host([frameless]) .root[dir="rtl"] .viewfinder.live .band { justify-content: flex-end; }
:host([frameless]) .band-label { background: rgba(5, 6, 10, .72); }

:host([frameless]) .modes,
:host([frameless]) .file > span,
:host([frameless]) .auto-label,
:host([frameless]) .status,
:host([frameless]) .hint.warn,
:host([frameless]) .idle-panel {
  background: var(--glass); border: 1px solid var(--glass-line); color: #fff;
  -webkit-backdrop-filter: blur(14px) saturate(1.6); backdrop-filter: blur(14px) saturate(1.6);
  box-shadow: 0 4px 18px rgba(0, 0, 0, .22);
}
:host([frameless]) .modes {
  position: absolute; z-index: 2; top: 12px; inset-inline-start: 12px; margin: 0;
  border-radius: 999px; padding: 3px; max-width: calc(100% - 106px);
}
:host([frameless]) .modes button { padding: 5px 12px; border-radius: 999px; min-width: 0;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: rgba(255, 255, 255, .74); transition: background .2s, color .2s; }
:host([frameless]) .modes button[aria-checked="true"] { background: rgba(255, 255, 255, .94); color: #0b0d12; font-weight: 600; flex: none; }

:host([frameless]) .controls { display: contents; }
:host([frameless]) .txt {
  position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap;
}
:host([frameless]) .ico { display: block; }
:host([frameless]) .toggle, :host([frameless]) .file { position: absolute; z-index: 2; top: 12px; }
:host([frameless]) .file { inset-inline-end: 12px; }
:host([frameless]) .toggle { inset-inline-end: 56px; }
:host([frameless][no-upload]) .toggle { inset-inline-end: 12px; }
:host([frameless]) .file > span, :host([frameless]) .auto-label {
  display: grid; place-items: center; width: 36px; height: 36px; padding: 0; border-radius: 50%;
  cursor: pointer; transition: background .2s, border-color .2s, transform .15s;
}
:host([frameless]) .file > span:active, :host([frameless]) .auto-label:active { transform: scale(.92); }
:host([frameless]) .auto { position: absolute; opacity: 0; width: 1px; height: 1px; margin: 0; }
:host([frameless]) .auto:checked + .auto-label { background: var(--mrz-accent); border-color: var(--mrz-accent); }
:host([frameless]) .auto:checked + .auto-label .ico { animation: mrz-spin 2.4s linear infinite; }
@keyframes mrz-spin { to { transform: rotate(360deg); } }

/* Shutter: centred in the dimmed area above the MRZ band. */
:host([frameless]) .scan {
  position: absolute; z-index: 2; inset-inline-end: 14px;
  top: calc(48px + (95% - var(--band) - 48px) / 2); transform: translateY(-50%);
  width: 54px; height: 54px; min-width: 0; padding: 0; border-radius: 50%;
  background: rgba(255, 255, 255, .12); border: 3px solid #fff;
  box-shadow: 0 4px 18px rgba(0, 0, 0, .35);
}
:host([frameless]) .scan::before {
  content: ""; position: absolute; inset: 3px; border-radius: 50%; background: #fff;
  transition: transform .15s, background .2s;
}
:host([frameless]) .scan:active::before { transform: scale(.86); }
:host([frameless]) .viewfinder.busy ~ .controls .scan::before { transform: scale(.62); background: var(--mrz-accent); }
:host([frameless]) .root:not(.live) .scan, :host([frameless]) .root:not(.live) .toggle { display: none; }

:host([frameless]) .status, :host([frameless]) .hint.warn {
  position: absolute; z-index: 2; left: 50%; right: auto; transform: translateX(-50%);
  width: max-content; max-width: calc(100% - 156px); margin: 0; min-height: 0;
  padding: 5px 12px; border-radius: 14px; font-size: 12.5px; line-height: 1.35;
  text-align: center; text-shadow: none; pointer-events: none;
}
:host([frameless]) .status { bottom: calc(5% + var(--band) + 18px); }
:host([frameless]) .status:empty { display: none; }
:host([frameless]) .status.error { color: #ffb4ab; }
:host([frameless]) .hint { display: none; }
:host([frameless]) .hint.warn { display: block; top: 58px; color: var(--mrz-warn); }
:host([frameless]) .root:has(.status.error) .hint.warn { display: none; }
@container (max-width: 440px) {
  :host([frameless]) .modes button { padding: 5px 10px; font-size: 12px; }
  :host([frameless]) .scan { width: 46px; height: 46px; inset-inline-end: 12px; }
  :host([frameless]) .status, :host([frameless]) .hint.warn { max-width: calc(100% - 136px); font-size: 12px; }
  :host([frameless]) .status { bottom: calc(5% + var(--band) + 14px); }
  /* No room for two bubbles: the tip replaces the attempt counter. */
  :host([frameless]) .root:has(.hint.warn) .status:not(.error) { display: none; }
  :host([frameless]) .hint.warn { top: 54px; }
}
:host([frameless]) .idle-panel { border-radius: 16px; color: rgba(255, 255, 255, .72); }
:host([frameless]) button:focus-visible,
:host([frameless]) .file input:focus-visible + span,
:host([frameless]) .auto:focus-visible + .auto-label { outline: 2px solid #fff; outline-offset: 2px; }

@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }
`;

const TEMPLATE = `
<div class="root">
<div class="modes" role="radiogroup">
  <button type="button" role="radio" data-mode="passport"></button>
  <button type="button" role="radio" data-mode="id"></button>
</div>
<div class="viewfinder" part="viewfinder">
  <video playsinline muted></video>
  <div class="guide" part="guide" aria-hidden="true">
    <div class="corner tl"></div><div class="corner tr"></div>
    <div class="corner bl"></div><div class="corner br"></div>
    <div class="sketch"><div class="photo"></div><div class="lines"><i></i><i></i><i></i><i></i></div></div>
    <div class="band" part="band"><span class="sample"></span><span class="band-label"></span></div>
  </div>
  <p class="hint"></p>
  <div class="idle">
    <div class="idle-panel">
      <button type="button" class="primary start" part="button"></button>
      <p class="drop"></p>
    </div>
  </div>
  <div class="flash"></div>
</div>
<div class="controls" part="controls">
  <button type="button" class="primary scan" part="button" disabled><span class="txt scan-text"></span></button>
  <label class="toggle"><input type="checkbox" class="auto"><span class="auto-label"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12a8 8 0 0 1-13.7 5.7"/><path d="M4 12a8 8 0 0 1 13.7-5.7"/><path d="M17.5 2.5v4h-4"/><path d="M6.5 21.5v-4h4"/></svg><span class="txt auto-text"></span></span></label>
  <label class="file"><input type="file" accept="image/*"><span part="button"><svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10.5" r="1.6"/><path d="m5 17.5 4.5-4 3.5 3 2.5-2 3.5 3"/></svg><span class="txt upload-text"></span></span></label>
</div>
<p class="status" part="status" role="status" aria-live="polite"></p>
</div>
`;

let sheet = null;
function styles(root) {
  // Constructable stylesheets work under a strict CSP (no 'unsafe-inline' needed).
  if ("adoptedStyleSheets" in Document.prototype && "replaceSync" in CSSStyleSheet.prototype) {
    if (!sheet) { sheet = new CSSStyleSheet(); sheet.replaceSync(CSS); }
    root.adoptedStyleSheets = [sheet];
  } else {
    const style = document.createElement("style");
    style.textContent = CSS;
    root.prepend(style);
  }
}

const fmt = (s, vars) => s.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");

export class MRZScanner extends HTMLElement {
  static observedAttributes = ["document", "no-upload", "lang"];

  #stream = null;
  #busy = false;
  #autoRun = 0;
  #tip = 0;
  #texts = LOCALES.en;
  #overrides = {};
  #language = "en";
  #langObserver = null;
  #el = {};
  headers = {};

  constructor() {
    super();
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = TEMPLATE;
    styles(root);
    const q = (s) => root.querySelector(s);
    this.#el = {
      modes: q(".modes"), viewfinder: q(".viewfinder"), video: q("video"), guide: q(".guide"),
      sample: q(".sample"), bandLabel: q(".band-label"), hint: q(".hint"), idle: q(".idle"),
      start: q(".start"), drop: q(".drop"), flash: q(".flash"), scan: q(".scan"), auto: q(".auto"),
      autoLabel: q(".auto-label"), autoText: q(".auto-text"), scanText: q(".scan-text"),
      fileLabel: q(".file"), file: q(".file input"), upload: q(".file > span"), uploadText: q(".upload-text"), status: q(".status"), root: q(".root"),
    };
    this.#bind();
    this.#renderTexts();
    this.#setMode("passport");
  }

  connectedCallback() {
    document.addEventListener("visibilitychange", this.#onVisibility);
    // Follow language switches anywhere above (SPAs usually change <html lang>).
    this.#langObserver = new MutationObserver(() => this.#applyLanguage());
    this.#langObserver.observe(document.documentElement,
      { attributes: true, attributeFilter: ["lang"], subtree: true });
    this.#applyLanguage();
    if (this.hasAttribute("autostart")) this.start();
  }

  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this.#onVisibility);
    this.#langObserver?.disconnect();
    this.stop();
  }

  attributeChangedCallback(name) {
    if (name === "document") {
      const mode = this.getAttribute("document");
      this.#el.modes.hidden = mode in MODES;
      this.#setMode(mode in MODES ? mode : "passport");
    } else if (name === "no-upload") {
      this.#el.fileLabel.hidden = this.hasAttribute("no-upload");
    } else if (name === "lang" && this.isConnected) {
      this.#applyLanguage();
    }
  }

  get texts() { return this.#texts; }
  set texts(value) {
    this.#overrides = value || {};
    this.#applyLanguage();
  }

  get language() { return this.#language; }

  get endpoint() { return this.getAttribute("endpoint") || DEFAULT_ENDPOINT; }
  set endpoint(value) { this.setAttribute("endpoint", value); }

  get active() { return this.#stream !== null; }

  // ---------- public API ----------

  async start() {
    if (this.#stream) return true;
    const t = this.#texts;
    if (!navigator.mediaDevices?.getUserMedia) {
      this.#status(t.noCameraApi, true);
      this.#emit("mrz-camera", { state: "error", error: "NotSupportedError" });
      return false;
    }
    try {
      this.#stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
      });
    } catch (e) {
      const known = { NotAllowedError: t.cameraDenied, NotFoundError: t.cameraMissing, NotReadableError: t.cameraBusy };
      this.#status(known[e.name] || fmt(t.cameraFailed, { message: e.message }), true);
      this.#emit("mrz-camera", { state: "error", error: e.name });
      return false;
    }
    const { video, idle, viewfinder, scan } = this.#el;
    video.srcObject = this.#stream;
    await video.play().catch(() => {});
    idle.hidden = true;
    viewfinder.classList.add("live");
    this.#el.root.classList.add("live");
    scan.disabled = false;
    this.#status(t.cameraReady);
    this.#emit("mrz-camera", { state: "started" });
    if (this.hasAttribute("auto-scan")) {
      this.#el.auto.checked = true;
      this.#runAuto();
    }
    return true;
  }

  stop() {
    this.#stopAuto();
    if (!this.#stream) return;
    for (const track of this.#stream.getTracks()) track.stop();
    this.#stream = null;
    const { video, idle, viewfinder, scan } = this.#el;
    video.srcObject = null;
    idle.hidden = false;
    viewfinder.classList.remove("live");
    this.#el.root.classList.remove("live");
    scan.disabled = true;
    this.#emit("mrz-camera", { state: "stopped" });
  }

  /** Capture one frame from the camera and recognize it. Resolves to the API body or null. */
  async scan() {
    this.#stopAuto();
    this.#status(this.#texts.recognizing);
    try {
      return this.#handle(await this.#scanFrame());
    } catch (e) {
      return this.#network(e);
    }
  }

  /** Recognize an image file or blob. Resolves to the API body or null. */
  async scanFile(file) {
    if (!(file instanceof Blob) || (file.type && !file.type.startsWith("image/"))) {
      this.#status(this.#texts.notImage, true);
      return null;
    }
    this.#stopAuto();
    this.#status(this.#texts.recognizing);
    this.#el.viewfinder.classList.add("busy");
    try {
      return this.#handle(await this.#post(file, file.name || "upload"));
    } catch (e) {
      return this.#network(e);
    } finally {
      this.#el.viewfinder.classList.remove("busy");
    }
  }

  /** Clear the status line and hints. */
  reset() {
    this.#stopAuto();
    this.#status(this.#stream ? this.#texts.cameraReady : "");
  }

  // ---------- internals ----------

  #bind() {
    const el = this.#el;
    for (const b of el.modes.querySelectorAll("button")) {
      b.addEventListener("click", () => this.#setMode(b.dataset.mode));
    }
    el.start.addEventListener("click", () => this.start());
    el.scan.addEventListener("click", () => this.scan());
    el.auto.addEventListener("change", () => {
      if (!el.auto.checked) { this.#stopAuto(); return; }
      if (!this.#stream) { el.auto.checked = false; this.#status(this.#texts.startFirst, true); return; }
      this.#runAuto();
    });
    el.file.addEventListener("change", () => {
      const f = el.file.files[0];
      el.file.value = "";
      if (f) this.scanFile(f);
    });
    const vf = el.viewfinder;
    for (const type of ["dragenter", "dragover"]) {
      vf.addEventListener(type, (e) => { e.preventDefault(); vf.classList.add("drag"); });
    }
    for (const type of ["dragleave", "drop"]) {
      vf.addEventListener(type, (e) => { e.preventDefault(); vf.classList.remove("drag"); });
    }
    vf.addEventListener("drop", (e) => {
      if (!this.hasAttribute("no-upload") && e.dataTransfer.files[0]) this.scanFile(e.dataTransfer.files[0]);
    });
  }

  #onVisibility = () => { if (document.hidden) this.stop(); };

  #detectLanguage() {
    const tag = this.closest("[lang]")?.getAttribute("lang") || document.documentElement.lang || "";
    const primary = tag.trim().toLowerCase().split(/[-_]/)[0];
    return primary in LOCALES ? primary : "en";
  }

  #applyLanguage() {
    const lang = this.#detectLanguage();
    const base = LOCALES[lang], own = this.#overrides;
    this.#language = lang;
    this.#texts = { ...base, ...own, errors: { ...base.errors, ...(own.errors || {}) } };
    const root = this.#el.root;
    root.lang = lang;
    root.dir = this.getAttribute("dir") || (RTL.has(lang) ? "rtl" : "ltr");
    this.#el.bandLabel.dir = root.dir;   // the guide itself stays left-to-right
    this.#renderTexts();
    if (!this.#el.status.classList.contains("error")) {
      this.#status(this.#stream ? this.#texts.cameraReady : "");
    }
  }

  #renderTexts() {
    const t = this.#texts, el = this.#el;
    el.modes.setAttribute("aria-label", t.documentType);
    el.modes.querySelector('[data-mode="passport"]').textContent = t.passport;
    el.modes.querySelector('[data-mode="id"]').textContent = t.id;
    el.bandLabel.textContent = t.band;
    el.start.textContent = t.startCamera;
    el.drop.textContent = t.dropHere;
    el.scanText.textContent = t.scan;
    el.autoText.textContent = t.autoScan;
    el.uploadText.textContent = t.upload;
    // Tooltips for the icon-only buttons of the frameless layout.
    el.scan.title = t.scan;
    el.autoLabel.title = t.autoScan;
    el.upload.title = t.upload;
    this.#hint(null);
  }

  #setMode(name) {
    const mode = MODES[name] || MODES.passport;
    const vf = this.#el.viewfinder;
    vf.dataset.mode = name;
    const root = this.#el.root;
    root.style.setProperty("--ar", mode.ar.toFixed(4));
    root.style.setProperty("--band", mode.band);
    this.#el.sample.textContent = mode.sample;
    for (const b of this.#el.modes.querySelectorAll("button")) {
      b.setAttribute("aria-checked", String(b.dataset.mode === name));
    }
  }

  #status(text, error = false) {
    this.#el.status.textContent = text;
    this.#el.status.classList.toggle("error", error);
  }

  #hint(text, warn = false) {
    this.#el.hint.textContent = text || this.#texts.hint;
    this.#el.hint.classList.toggle("warn", warn);
  }

  #emit(type, detail) {
    this.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true }));
  }

  // Map the guide to video pixels (the video uses object-fit: cover) and grab that area.
  #capture() {
    const { video: v, viewfinder, guide } = this.#el;
    const vw = v.videoWidth, vh = v.videoHeight;
    if (!vw || !vh) return null;
    const box = viewfinder.getBoundingClientRect();
    const g = guide.getBoundingClientRect();
    const scale = Math.max(box.width / vw, box.height / vh);
    const ox = (box.width - vw * scale) / 2, oy = (box.height - vh * scale) / 2;
    const m = 0.06;
    let sx = (g.left - box.left - ox) / scale - (g.width / scale) * m;
    let sy = (g.top - box.top - oy) / scale - (g.height / scale) * m;
    let sw = (g.width / scale) * (1 + 2 * m), sh = (g.height / scale) * (1 + 2 * m);
    sx = Math.max(0, sx); sy = Math.max(0, sy);
    sw = Math.min(vw - sx, sw); sh = Math.min(vh - sy, sh);
    const k = Math.min(1, MAX_SIDE / Math.max(sw, sh));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(sw * k);
    canvas.height = Math.round(sh * k);
    canvas.getContext("2d").drawImage(v, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
    return canvas;
  }

  async #scanFrame() {
    if (this.#busy) return null;
    const canvas = this.#capture();
    if (!canvas) { this.#status(this.#texts.waitingCamera); return null; }
    this.#busy = true;
    const vf = this.#el.viewfinder;
    vf.classList.add("busy");
    this.#el.flash.classList.add("on");
    requestAnimationFrame(() => requestAnimationFrame(() => this.#el.flash.classList.remove("on")));
    try {
      const blob = await new Promise((r) => canvas.toBlob(r, "image/jpeg", 0.92));
      canvas.width = canvas.height = 0;   // drop the pixels right away
      return await this.#post(blob, "frame.jpg");
    } finally {
      this.#busy = false;
      vf.classList.remove("busy");
    }
  }

  async #post(blob, name) {
    const form = new FormData();
    form.append("file", blob, name);
    const extra = typeof this.headers === "function" ? await this.headers() : this.headers;
    const res = await fetch(this.endpoint, {
      method: "POST",
      body: form,
      cache: "no-store",
      credentials: this.getAttribute("credentials") || "same-origin",
      headers: extra || {},
    });
    let body = null;
    try { body = await res.json(); } catch { /* non-JSON answer */ }
    return { status: res.status, body };
  }

  #handle(res, quiet = false) {
    if (!res) return null;
    const t = this.#texts, { status, body } = res;
    if (status === 200 && body?.fields) {
      this.#status(body.valid ? t.allMatch : t.someFail);
      this.#hint(null);
      if (body.valid) {
        const vf = this.#el.viewfinder;
        vf.classList.add("ok");
        setTimeout(() => vf.classList.remove("ok"), 1500);
        if (navigator.userActivation?.hasBeenActive) navigator.vibrate?.(80);
        if (this.hasAttribute("stop-on-result")) this.stop();
      }
      this.#emit("mrz-result", body);
      return body;
    }
    const err = body?.detail || {};
    if (err.error === "mrz_not_found") {
      const tip = t.tips[this.#tip++ % t.tips.length];
      this.#hint(tip, true);
      if (!quiet) this.#status(`${t.notFound} ${tip}`, true);
    } else {
      this.#status(t.errors[err.error] || err.message || fmt(t.requestFailed, { status }), true);
    }
    if (!quiet || err.error !== "mrz_not_found") {
      this.#emit("mrz-error", { status, error: err.error || "http_error", message: err.message || "" });
    }
    return null;
  }

  #network(e) {
    this.#status(fmt(this.#texts.networkError, { message: e.message }), true);
    this.#emit("mrz-error", { status: 0, error: "network_error", message: e.message });
    return null;
  }

  async #runAuto() {
    const run = ++this.#autoRun, t = this.#texts;
    const limit = Number(this.getAttribute("max-attempts")) || 30;
    for (let i = 1; i <= limit && run === this.#autoRun && this.#stream; i++) {
      this.#status(fmt(t.attempt, { i, n: limit }));
      let res;
      try { res = await this.#scanFrame(); } catch (e) { this.#network(e); break; }
      if (run !== this.#autoRun) return;
      const notFound = res?.body?.detail?.error === "mrz_not_found";
      if (res && res.status !== 200 && !notFound) { this.#handle(res); break; }
      const body = this.#handle(res, true);
      if (body?.valid) { this.#stopAuto(false); return; }
      await new Promise((r) => setTimeout(r, AUTO_PAUSE_MS));
    }
    if (run === this.#autoRun) {
      this.#stopAuto();
      if (!this.#el.status.classList.contains("error")) this.#status(t.autoStopped);
    }
  }

  #stopAuto(resetHint = true) {
    this.#autoRun++;
    this.#el.auto.checked = false;
    if (resetHint) this.#hint(null);
  }
}

if (!customElements.get("mrz-scanner")) customElements.define("mrz-scanner", MRZScanner);
