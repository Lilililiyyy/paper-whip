import { createElement } from "react";
import type { SVGProps } from "react";

/* Icon geometry from Lucide v0.511.0. See ../public/licenses/LUCIDE.md. */
type Glyph = [tag: string, attributes: Record<string, string | number>];
type IconProps = SVGProps<SVGSVGElement> & { size?: number };

function icon(glyphs: Glyph[]) {
  return function Icon({ size = 24, ...props }: IconProps) {
    return (
      <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>
        {glyphs.map(([tag, attributes]) => createElement(tag, attributes))}
      </svg>
    );
  };
}

export const ArrowDown = icon([
  ["path", {"d": "M12 5v14", "key": "s699le"}],
  ["path", {"d": "m19 12-7 7-7-7", "key": "1idqje"}],
]);

export const ArrowUp = icon([
  ["path", {"d": "m5 12 7-7 7 7", "key": "hav0vg"}],
  ["path", {"d": "M12 19V5", "key": "x0mq9r"}],
]);

export const ArrowUpRight = icon([
  ["path", {"d": "M7 7h10v10", "key": "1tivn9"}],
  ["path", {"d": "M7 17 17 7", "key": "1vkiza"}],
]);

export const BookOpen = icon([
  ["path", {"d": "M12 7v14", "key": "1akyts"}],
  ["path", {"d": "M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z", "key": "ruj8y"}],
]);

export const CalendarDays = icon([
  ["path", {"d": "M8 2v4", "key": "1cmpym"}],
  ["path", {"d": "M16 2v4", "key": "4m81vk"}],
  ["rect", {"width": "18", "height": "18", "x": "3", "y": "4", "rx": "2", "key": "1hopcy"}],
  ["path", {"d": "M3 10h18", "key": "8toen8"}],
  ["path", {"d": "M8 14h.01", "key": "6423bh"}],
  ["path", {"d": "M12 14h.01", "key": "1etili"}],
  ["path", {"d": "M16 14h.01", "key": "1gbofw"}],
  ["path", {"d": "M8 18h.01", "key": "lrp35t"}],
  ["path", {"d": "M12 18h.01", "key": "mhygvu"}],
  ["path", {"d": "M16 18h.01", "key": "kzsmim"}],
]);

export const Camera = icon([
  ["path", {"d": "M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z", "key": "1tc9qg"}],
  ["circle", {"cx": "12", "cy": "13", "r": "3", "key": "1vg3eu"}],
]);

export const ChartNoAxesCombined = icon([
  ["path", {"d": "M12 16v5", "key": "zza2cw"}],
  ["path", {"d": "M16 14v7", "key": "1g90b9"}],
  ["path", {"d": "M20 10v11", "key": "1iqoj0"}],
  ["path", {"d": "m22 3-8.646 8.646a.5.5 0 0 1-.708 0L9.354 8.354a.5.5 0 0 0-.707 0L2 15", "key": "1fw8x9"}],
  ["path", {"d": "M4 18v3", "key": "1yp0dc"}],
  ["path", {"d": "M8 14v7", "key": "n3cwzv"}],
]);

export const Check = icon([
  ["path", {"d": "M20 6 9 17l-5-5", "key": "1gmf2c"}],
]);

export const ChevronDown = icon([
  ["path", {"d": "m6 9 6 6 6-6", "key": "qrunsl"}],
]);

export const CircleAlert = icon([
  ["circle", {"cx": "12", "cy": "12", "r": "10", "key": "1mglay"}],
  ["line", {"x1": "12", "x2": "12", "y1": "8", "y2": "12", "key": "1pkeuh"}],
  ["line", {"x1": "12", "x2": "12.01", "y1": "16", "y2": "16", "key": "4dfq90"}],
]);

export const ClipboardList = icon([
  ["rect", {"width": "8", "height": "4", "x": "8", "y": "2", "rx": "1", "ry": "1", "key": "tgr4d6"}],
  ["path", {"d": "M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2", "key": "116196"}],
  ["path", {"d": "M12 11h4", "key": "1jrz19"}],
  ["path", {"d": "M12 16h4", "key": "n85exb"}],
  ["path", {"d": "M8 11h.01", "key": "1dfujw"}],
  ["path", {"d": "M8 16h.01", "key": "18s6g9"}],
]);

export const Cloud = icon([
  ["path", {"d": "M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z", "key": "p7xjir"}],
]);

export const Coffee = icon([
  ["path", {"d": "M10 2v2", "key": "7u0qdc"}],
  ["path", {"d": "M14 2v2", "key": "6buw04"}],
  ["path", {"d": "M16 8a1 1 0 0 1 1 1v8a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4V9a1 1 0 0 1 1-1h14a4 4 0 1 1 0 8h-1", "key": "pwadti"}],
  ["path", {"d": "M6 2v2", "key": "colzsn"}],
]);

export const FileText = icon([
  ["path", {"d": "M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z", "key": "1rqfz7"}],
  ["path", {"d": "M14 2v4a2 2 0 0 0 2 2h4", "key": "tnqrlb"}],
  ["path", {"d": "M10 9H8", "key": "b1mrlr"}],
  ["path", {"d": "M16 13H8", "key": "t4e002"}],
  ["path", {"d": "M16 17H8", "key": "z1uh3a"}],
]);

export const FolderOpen = icon([
  ["path", {"d": "m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2", "key": "usdka0"}],
]);

export const Image = icon([
  ["rect", {"width": "18", "height": "18", "x": "3", "y": "3", "rx": "2", "ry": "2", "key": "1m3agn"}],
  ["circle", {"cx": "9", "cy": "9", "r": "2", "key": "af1f0g"}],
  ["path", {"d": "m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21", "key": "1xmnt7"}],
]);

export const LoaderCircle = icon([
  ["path", {"d": "M21 12a9 9 0 1 1-6.219-8.56", "key": "13zald"}],
]);

export const Pause = icon([
  ["rect", {"x": "14", "y": "4", "width": "4", "height": "16", "rx": "1", "key": "zuxfzm"}],
  ["rect", {"x": "6", "y": "4", "width": "4", "height": "16", "rx": "1", "key": "1okwgv"}],
]);

export const Pin = icon([
  ["path", {"d": "M12 17v5", "key": "bb1du9"}],
  ["path", {"d": "M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z", "key": "1nkz8b"}],
]);

export const Play = icon([
  ["polygon", {"points": "6 3 20 12 6 21 6 3", "key": "1oa8hb"}],
]);

export const Plus = icon([
  ["path", {"d": "M5 12h14", "key": "1ays0h"}],
  ["path", {"d": "M12 5v14", "key": "s699le"}],
]);

export const Radio = icon([
  ["path", {"d": "M4.9 19.1C1 15.2 1 8.8 4.9 4.9", "key": "1vaf9d"}],
  ["path", {"d": "M7.8 16.2c-2.3-2.3-2.3-6.1 0-8.5", "key": "u1ii0m"}],
  ["circle", {"cx": "12", "cy": "12", "r": "2", "key": "1c9p78"}],
  ["path", {"d": "M16.2 7.8c2.3 2.3 2.3 6.1 0 8.5", "key": "1j5fej"}],
  ["path", {"d": "M19.1 4.9C23 8.8 23 15.1 19.1 19", "key": "10b0cb"}],
]);

export const Save = icon([
  ["path", {"d": "M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z", "key": "1c8476"}],
  ["path", {"d": "M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7", "key": "1ydtos"}],
  ["path", {"d": "M7 3v4a1 1 0 0 0 1 1h7", "key": "t51u73"}],
]);

export const Settings2 = icon([
  ["path", {"d": "M20 7h-9", "key": "3s1dr2"}],
  ["path", {"d": "M14 17H5", "key": "gfn3mx"}],
  ["circle", {"cx": "17", "cy": "17", "r": "3", "key": "18b49y"}],
  ["circle", {"cx": "7", "cy": "7", "r": "3", "key": "dfmy0x"}],
]);

export const Shield = icon([
  ["path", {"d": "M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z", "key": "oel41y"}],
]);

export const SlidersHorizontal = icon([
  ["line", {"x1": "21", "x2": "14", "y1": "4", "y2": "4", "key": "obuewd"}],
  ["line", {"x1": "10", "x2": "3", "y1": "4", "y2": "4", "key": "1q6298"}],
  ["line", {"x1": "21", "x2": "12", "y1": "12", "y2": "12", "key": "1iu8h1"}],
  ["line", {"x1": "8", "x2": "3", "y1": "12", "y2": "12", "key": "ntss68"}],
  ["line", {"x1": "21", "x2": "16", "y1": "20", "y2": "20", "key": "14d8ph"}],
  ["line", {"x1": "12", "x2": "3", "y1": "20", "y2": "20", "key": "m0wm8r"}],
  ["line", {"x1": "14", "x2": "14", "y1": "2", "y2": "6", "key": "14e1ph"}],
  ["line", {"x1": "8", "x2": "8", "y1": "10", "y2": "14", "key": "1i6ji0"}],
  ["line", {"x1": "16", "x2": "16", "y1": "18", "y2": "22", "key": "1lctlv"}],
]);

export const Sparkles = icon([
  ["path", {"d": "M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z", "key": "4pj2yx"}],
  ["path", {"d": "M20 3v4", "key": "1olli1"}],
  ["path", {"d": "M22 5h-4", "key": "1gvqau"}],
  ["path", {"d": "M4 17v2", "key": "vumght"}],
  ["path", {"d": "M5 18H3", "key": "zchphs"}],
]);

export const Table2 = icon([
  ["path", {"d": "M9 3H5a2 2 0 0 0-2 2v4m6-6h10a2 2 0 0 1 2 2v4M9 3v18m0 0h10a2 2 0 0 0 2-2V9M9 21H5a2 2 0 0 1-2-2V9m0 0h18", "key": "gugj83"}],
]);

export const Square = icon([
  ["rect", { x: 6, y: 6, width: 12, height: 12, rx: 2 }],
]);

export const Trash2 = icon([
  ["path", {"d": "M3 6h18", "key": "d0wm0j"}],
  ["path", {"d": "M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6", "key": "4alrt4"}],
  ["path", {"d": "M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2", "key": "v07s0e"}],
  ["line", {"x1": "10", "x2": "10", "y1": "11", "y2": "17", "key": "1uufr5"}],
  ["line", {"x1": "14", "x2": "14", "y1": "11", "y2": "17", "key": "xtxkd"}],
]);
