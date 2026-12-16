import { isGarudaPaymentsLive } from "../../flag";
import { OrderTracker } from "../OrderTracker";

export default async function OrderPage({
  params,
}: {
  params: Promise<{ orderId: string }>;
}) {
  const { orderId } = await params;
  return (
    <OrderTracker orderId={orderId} paymentsLive={isGarudaPaymentsLive()} />
  );
}
