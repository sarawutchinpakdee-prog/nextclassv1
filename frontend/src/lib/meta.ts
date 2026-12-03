import { BookOpen, CalendarClock, DoorOpen, GraduationCap, Link2, ShieldCheck, Users, type LucideIcon } from "lucide-react";

export const DATASET_META: Record<string, { icon: LucideIcon; label: string; short: string }> = {
  teachers: { icon: Users, label: "ครูผู้สอน", short: "ครู" },
  subjects: { icon: BookOpen, label: "รายวิชา", short: "วิชา" },
  rooms: { icon: DoorOpen, label: "ห้องเรียน/สถานที่", short: "ห้อง" },
  classes: { icon: GraduationCap, label: "กลุ่มผู้เรียน", short: "ชั้นเรียน" },
  timeslots: { icon: CalendarClock, label: "คาบเวลา", short: "คาบ" },
  teaching_assignments: { icon: Link2, label: "การมอบหมายการสอน", short: "มอบหมาย" },
  constraints: { icon: ShieldCheck, label: "เงื่อนไข", short: "เงื่อนไข" },
};

export const DATASET_ORDER = Object.keys(DATASET_META);

export const DAY_TH: Record<string, string> = {
  MON: "จ.", TUE: "อ.", WED: "พ.", THU: "พฤ.", FRI: "ศ.", SAT: "ส.", SUN: "อา.",
};

export const ROOM_TYPE_TH: Record<string, string> = {
  general: "ห้องเรียนทั่วไป", science_lab: "ห้องแล็บวิทย์", computer_lab: "ห้องคอมพิวเตอร์",
  music: "ห้องดนตรี", art: "ห้องศิลปะ", gym: "โรงยิม", library: "ห้องสมุด",
};

export function cn(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}
