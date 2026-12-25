export type AllocStatus = "unlinked" | "partial" | "complete" | "over" | "unknown";

export interface AllocationInput {
  ocr_amount_paise: number;
  linked_paise: number;
}

export function allocationOf(
  voucher: AllocationInput,
  tolerancePaise = 100
): { status: AllocStatus; remainingPaise: number } {
  const totalPaise = Math.max(0, voucher.ocr_amount_paise || 0);
  const linkedPaise = Math.max(0, voucher.linked_paise || 0);
  if (linkedPaise === 0) return { status: "unlinked", remainingPaise: totalPaise };
  if (totalPaise === 0) return { status: "unknown", remainingPaise: 0 };

  const difference = totalPaise - linkedPaise;
  if (difference < -tolerancePaise) return { status: "over", remainingPaise: 0 };
  if (difference <= tolerancePaise) return { status: "complete", remainingPaise: 0 };
  return { status: "partial", remainingPaise: difference };
}

export function allocationLabel(voucher: AllocationInput, fmt: (paise: number) => string): string {
  const allocation = allocationOf(voucher);
  const linkedPaise = Math.max(0, voucher.linked_paise || 0);
  const totalPaise = Math.max(0, voucher.ocr_amount_paise || 0);
  if (allocation.status === "unlinked") return "Not linked";
  if (allocation.status === "unknown") return "Linked · total unknown";
  if (allocation.status === "complete") return "Fully allocated";
  if (allocation.status === "over") return `Over-linked by ${fmt(linkedPaise - totalPaise)}`;
  return `Partly linked · ${fmt(linkedPaise)} of ${fmt(totalPaise)} (${fmt(allocation.remainingPaise)} remaining)`;
}

export function tdsBridge(grossPaise: number, bankPaise: number): { tdsPaise: number } | null {
  if (grossPaise <= bankPaise || bankPaise < 0 || grossPaise < 0) return null;
  return { tdsPaise: grossPaise - bankPaise };
}
