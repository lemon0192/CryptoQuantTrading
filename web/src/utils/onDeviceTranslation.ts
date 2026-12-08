type TranslationAvailability = "available" | "downloadable" | "downloading" | "unavailable";

type TranslationPairOptions = {
  sourceLanguage: "en";
  targetLanguage: "ko";
};

interface BrowserTranslationSession {
  translate(text: string): Promise<string>;
}

interface BrowserTranslationMonitor extends EventTarget {}

interface BrowserTranslatorApi {
  availability(options: TranslationPairOptions): Promise<TranslationAvailability>;
  create(
    options: TranslationPairOptions & {
      monitor?: (monitor: BrowserTranslationMonitor) => void;
    },
  ): Promise<BrowserTranslationSession>;
}

type TranslationWindow = Window & { Translator?: BrowserTranslatorApi };

export type OnDeviceTranslationAvailability = TranslationAvailability | "unsupported";

const ENGLISH_TO_KOREAN: TranslationPairOptions = {
  sourceLanguage: "en",
  targetLanguage: "ko",
};

let translatorPromise: Promise<BrowserTranslationSession> | null = null;

function getTranslatorApi(): BrowserTranslatorApi | undefined {
  if (typeof window === "undefined") return undefined;
  return (window as TranslationWindow).Translator;
}

export async function getOnDeviceTranslationAvailability(): Promise<OnDeviceTranslationAvailability> {
  const api = getTranslatorApi();
  if (!api) return "unsupported";

  try {
    return await api.availability(ENGLISH_TO_KOREAN);
  } catch {
    return "unsupported";
  }
}

function getOrCreateTranslator(onDownloadProgress?: (percent: number) => void) {
  const api = getTranslatorApi();
  if (!api) {
    return Promise.reject(new Error("현재 브라우저는 기기 내 번역을 지원하지 않아요."));
  }

  if (!translatorPromise) {
    const created = api.create({
      ...ENGLISH_TO_KOREAN,
      monitor: (monitor) => {
        monitor.addEventListener("downloadprogress", (event) => {
          const loaded = (event as Event & { loaded?: unknown }).loaded;
          if (typeof loaded === "number" && Number.isFinite(loaded)) {
            onDownloadProgress?.(Math.max(0, Math.min(100, Math.round(loaded * 100))));
          }
        });
      },
    });
    translatorPromise = created;
    void created.catch(() => {
      if (translatorPromise === created) translatorPromise = null;
    });
  }

  return translatorPromise;
}

export async function translateEnglishSummaryToKorean(
  text: string,
  onDownloadProgress?: (percent: number) => void,
): Promise<string> {
  const translator = await getOrCreateTranslator(onDownloadProgress);
  const translated = (await translator.translate(text.trim())).trim();
  if (!translated) throw new Error("번역 결과가 비어 있어요. 다시 시도해 주세요.");
  return translated;
}
