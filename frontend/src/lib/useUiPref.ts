import { useCallback, useState } from "react";

function readPreference<T>(key: string, defaultValue: T): T {
  if (typeof window === "undefined") return defaultValue;
  const stored = window.localStorage.getItem(key);
  if (stored === null) return defaultValue;
  try {
    return JSON.parse(stored) as T;
  } catch (error) {
    console.warn(`Ignoring invalid saved UI preference "${key}".`, error);
    return defaultValue;
  }
}

export function useUiPref<T>(key: string, defaultValue: T): [T, (value: T) => void] {
  const [value, setValue] = useState(() => readPreference(key, defaultValue));
  const save = useCallback(
    (nextValue: T) => {
      window.localStorage.setItem(key, JSON.stringify(nextValue));
      setValue(nextValue);
    },
    [key]
  );
  return [value, save];
}
