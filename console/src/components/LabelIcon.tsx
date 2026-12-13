import { ArrowLeftRight, CircleCheck, Clock, Copy, Search, Undo2 } from "lucide-react";

import type { DiagnosisLabel } from "../api/types";

const ICONS = {
  stuck: ArrowLeftRight,
  reversed: Undo2,
  credited_late: Clock,
  duplicate: Copy,
  no_fault: CircleCheck,
};

export function LabelIcon({ label }: { label: DiagnosisLabel | undefined }) {
  const Icon = label ? ICONS[label] : Search;
  return <Icon size={17} />;
}
