/** The immigration outcome is distinct from the operational CRM workflow. */
export const VOA_STAGE_LABEL = {
  received: "Application received",
  in_review: "Documents in review",
  blocked: "On hold · check your tracker or contact the visa team",
  submitted: "Submitted to Immigration",
  approved: "Approved · awaiting delivery",
  rejected: "Application declined",
  delivered: "Document delivered",
  refunded: "Payment refunded",
} as const;

export type VoaStage = keyof typeof VOA_STAGE_LABEL;

export function closedVoaStage(stage?: VoaStage) {
  return stage === "delivered" || stage === "refunded" || stage === "rejected";
}
