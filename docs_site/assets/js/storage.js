// Browsers throw on any use of storage when the reader has blocked it.
function store(name) {
  return {
    get(key) {
      try {
        return window[name].getItem(key);
      } catch {
        return null;
      }
    },
    set(key, value) {
      try {
        window[name].setItem(key, value);
      } catch {}
    },
  };
}

export const preferences = store("localStorage");
export const session = store("sessionStorage");
