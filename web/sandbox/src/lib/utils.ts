import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

/** Tailwind classes, joined, the later winning where two clash. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
