import { isGarudaPaymentsLive } from "../../flag";
import { PassportStep } from "../UploadFlow";

export default async function UploadPage({
  params,
}: {
  params: Promise<{ resultId: string }>;
}) {
  const { resultId } = await params;
  return (
    <PassportStep
      key={resultId}
      resultId={resultId}
      assisted={!isGarudaPaymentsLive()}
    />
  );
}
