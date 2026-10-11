export type ThemeName = "day" | "twilight" | "night";
export declare const ROLES: readonly string[];
export declare const SCALE: Record<string, unknown>;
export declare const PALETTES: Record<ThemeName, Record<string, string>>;
export declare const THEME_COLOR: Record<ThemeName, string>;
export declare function hexToChannels(hex: string): string;
