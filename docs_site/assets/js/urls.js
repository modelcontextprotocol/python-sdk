/** The URL of a path such as "/servers/tools/". The site is also served under /v2/, so "/" may not be its root. */
export const urlOf = (path) => document.documentElement.dataset.root + path.slice(1);

export async function download(path) {
  const response = await fetch(urlOf(path));
  if (!response.ok) throw new Error(`${path} returned HTTP ${response.status}`);
  return response;
}

export const downloadJson = async (path) => (await download(path)).json();

/** Call an async function once and reuse its result. After a failure, the next call tries again. */
export function once(load) {
  let result;
  return () =>
    (result ??= load().catch((error) => {
      result = undefined;
      throw error;
    }));
}
