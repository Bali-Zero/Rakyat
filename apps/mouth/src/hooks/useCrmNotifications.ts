/**
 * useCrmNotifications Hook
 *
 * Hook per notifiche e alert del CRM:
 * - Documenti in scadenza
 * - Pratiche da completare
 * - Passaporti in scadenza
 * - Nuovi clienti
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import {
  getSessionEpoch,
  isSessionStorageEvent,
  SESSION_CHANGED_EVENT,
} from "@/lib/auth/session-signal";
import { deadlineDays } from "@/lib/portal/deadline-days";
import type {
  ExpiryAlert,
  Practice,
  RenewalAlert,
  Interaction,
} from "@/lib/api/crm/crm.types";

interface Notification {
  id: string;
  type: "expiry" | "overdue" | "new_client" | "status_change" | "portal_upload";
  title: string;
  message: string;
  severity: "low" | "medium" | "high" | "critical";
  createdAt: string;
  read: boolean;
  actionUrl?: string;
  metadata?: Record<string, any>;
}

interface CrmAlert {
  id: number;
  client_id: number;
  alert_type: string;
  status: string;
  message: string | null;
  email_subject: string | null;
  created_at: string;
  sent_at: string | null;
}

interface UseCrmNotificationsOptions {
  unreadOnly?: boolean;
  autoRefresh?: boolean;
  refreshInterval?: number;
  withWhatsApp?: boolean;
}

const NOTIFICATION_ICONS = {
  expiry: "Calendar",
  overdue: "AlertTriangle",
  new_client: "UserPlus",
  status_change: "RefreshCw",
  portal_upload: "Upload",
} as const;

const NOTIFICATION_COLORS = {
  low: "blue",
  medium: "yellow",
  high: "orange",
  critical: "red",
} as const;

// 200 is the server maximum accepted by the backend (le=200).
const NOTIFICATIONS_LIMIT = 200;

// Bell row titles by alert_type: who did it, then what. A profile row is either
// a saved update or a contact change request, so its title claims neither.
const BELL_TITLES: Record<string, string> = {
  portal_document_upload: " uploaded a document",
  wa_human_handoff: " asked for a human on WhatsApp",
  portal_profile_update: ": profile change",
};

/**
 * Hook per expiry alerts come notifiche
 */
/**
 * What the bell says of a paper that ends. A passport is still valid on its last
 * day, counted in Bali days as on the client portal; every other paper is expired
 * that day (owner, 2026-11-03) and keeps the server's count.
 */
function expiryWarning(
  alert: ExpiryAlert,
): Pick<Notification, "message" | "severity"> {
  const isPassport = alert.document_type?.toLowerCase().includes("passport");
  const passportDays = isPassport ? deadlineDays(alert.expiry_date) : null;
  if (passportDays === 0) return { message: "Expires today", severity: "high" };
  const days = passportDays ?? alert.days_until_expiry;
  return {
    message:
      days <= 0 ? `Expired on ${alert.expiry_date}` : `Expires in ${days} days`,
    severity:
      alert.alert_color === "expired"
        ? "critical"
        : alert.alert_color === "red"
          ? "high"
          : alert.alert_color === "yellow"
            ? "medium"
            : "low",
  };
}

function watchSession(refresh: () => void) {
  const storage = (event: StorageEvent) => {
    if (isSessionStorageEvent(event)) refresh();
  };
  window.addEventListener(SESSION_CHANGED_EVENT, refresh);
  window.addEventListener("storage", storage);
  return () => {
    window.removeEventListener(SESSION_CHANGED_EVENT, refresh);
    window.removeEventListener("storage", storage);
  };
}

export function useCrmNotifications(options: UseCrmNotificationsOptions = {}) {
  const {
    unreadOnly = false,
    autoRefresh = true,
    refreshInterval = 5 * 60 * 1000, // 5 minutes
  } = options;

  // Pending work has no read acknowledgement. Keep it outside the list
  // so a slow desk cannot hold up or reorder the other notifications.
  const epoch = useSyncExternalStore(watchSession, getSessionEpoch, () => 0);
  const whatsapp = useQuery({
    queryKey: ["crm", "notifications", "whatsapp", epoch],
    enabled: options.withWhatsApp === true,
    retry: false,
    gcTime: 0,
    refetchInterval: autoRefresh ? 60000 : false,
    queryFn: async () => {
      const data = await api.crm.request<{ pending: number }>(
        "/api/crm/notifications/whatsapp?summary=true",
        { cache: "no-store" },
      );
      if (!Number.isSafeInteger(data.pending) || data.pending < 0)
        throw new Error("Invalid WhatsApp summary");
      return data.pending;
    },
  });

  const queryClient = useQueryClient();
  // Ids the user marked read, with the item's createdAt at that moment; kept
  // for the life of the hook so a poll that returns the same items does not
  // bring them back as unread. A portal item counts as read only while its
  // polled createdAt is the remembered one: a re-armed alert moves created_at
  // and shows unread again. Expiry items regenerate createdAt on every poll,
  // so they are remembered by id alone.
  const [readAcks, setReadAcks] = useState<ReadonlyMap<string, string>>(
    () => new Map(),
  );

  // Use expiry alerts + portal upload alerts as notifications
  const query = useQuery({
    queryKey: ["crm", "notifications", "all", { unreadOnly }],
    queryFn: async () => {
      let clientAlertsFailed = false;
      const [alerts, portalAlerts] = await Promise.all([
        api.crm.getExpiryAlerts({ limit: 50 }),
        api.crm
          .request<CrmAlert[]>(
            `/api/crm/notifications?limit=${NOTIFICATIONS_LIMIT}`,
          )
          .catch(() => {
            clientAlertsFailed = true;
            return [] as CrmAlert[];
          }),
      ]);

      // Map expiry alerts to notifications. One stamp for the whole fetch, so the
      // newest-first sort below keeps the server's urgency order.
      const stampedAt = new Date().toISOString();
      const expiryNotifs: Notification[] = alerts.map(
        (alert: ExpiryAlert): Notification => ({
          // entity_type is part of the id: clients, family members and
          // documents each number their rows from their own sequence.
          id: `expiry-${alert.entity_type}-${alert.entity_id}-${alert.document_type}`,
          type: "expiry",
          title: `${alert.entity_name} - ${alert.document_type}`,
          ...expiryWarning(alert),
          createdAt: stampedAt,
          read: false,
          actionUrl: `/clients/${alert.client_id}`,
          metadata: {
            clientId: alert.client_id,
            entityId: alert.entity_id,
            daysUntilExpiry: alert.days_until_expiry,
          },
        }),
      );

      // Map portal upload alerts to notifications
      const portalNotifs: Notification[] = (portalAlerts || []).map(
        (alert: CrmAlert): Notification => ({
          id: `portal-${alert.id}`,
          type: "portal_upload",
          title: `${(alert as any).client_name || "A client"}${BELL_TITLES[alert.alert_type] ?? ": new alert"}`,
          message: alert.message || "",
          severity: "medium",
          createdAt: alert.created_at,
          read: alert.status !== "pending",
          actionUrl: `/clients/${alert.client_id}`,
          metadata: { clientId: alert.client_id },
        }),
      );

      // Merge and sort by date (newest first)
      const items = [...expiryNotifs, ...portalNotifs].sort(
        (a, b) =>
          new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime(),
      );
      return { items, clientAlertsFailed };
    },
    refetchInterval: autoRefresh ? refreshInterval : false,
    staleTime: 60 * 1000, // 1 minute
  });

  const notifications = useMemo(
    () =>
      (query.data?.items || []).map((n) => {
        if (n.read) return n;
        const ack = readAcks.get(n.id);
        if (ack === undefined) return n;
        if (n.type === "portal_upload" && ack !== n.createdAt) return n;
        return { ...n, read: true };
      }),
    [query.data, readAcks],
  );

  const unreadCount = useMemo(
    () => notifications.filter((n) => !n.read).length,
    [notifications],
  );

  const markAsRead = useCallback(
    (notificationId: string) => {
      const item = (query.data?.items || []).find(
        (n) => n.id === notificationId,
      );
      const createdAt = item?.createdAt ?? "";
      setReadAcks((prev) => {
        if (prev.get(notificationId) === createdAt) return prev;
        const next = new Map(prev);
        next.set(notificationId, createdAt);
        return next;
      });
    },
    [query.data],
  );

  const markAllAsRead = useCallback(() => {
    setReadAcks((prev) => {
      const next = new Map(prev);
      for (const n of query.data?.items || []) next.set(n.id, n.createdAt);
      return next;
    });
  }, [query.data]);

  return {
    notifications,
    unreadCount,
    whatsappPending: whatsapp.isError ? undefined : whatsapp.data,
    whatsappFailed: whatsapp.isError,
    whatsappLoading: whatsapp.isLoading,
    isLoading: query.isLoading,
    isError: query.isError,
    error: query.error,
    clientAlertsFailed: query.data?.clientAlertsFailed ?? false,
    refetch: query.refetch,
    markAsRead,
    markAllAsRead,
  };
}

/**
 * Hook per alert scadenze
 */
export function useExpiryAlerts(params?: {
  alertColor?: "expired" | "red" | "yellow";
  assignedTo?: string;
  limit?: number;
}) {
  return useQuery({
    queryKey: ["crm", "alerts", "expiry", params],
    queryFn: async (): Promise<ExpiryAlert[]> => {
      return api.crm.getExpiryAlerts(params);
    },
    staleTime: 5 * 60 * 1000, // 5 minutes
  });
}

/**
 * Hook per expiry alerts summary
 */
export function useExpiryAlertsSummary() {
  return useQuery({
    queryKey: ["crm", "alerts", "expiry-summary"],
    queryFn: async () => {
      return api.crm.getExpiryAlertsSummary();
    },
    staleTime: 5 * 60 * 1000,
  });
}

/**
 * Hook per pratiche in scadenza
 */
export function useUpcomingRenewals(days: number = 90) {
  return useQuery({
    queryKey: ["crm", "alerts", "renewals", days],
    queryFn: async (): Promise<Practice[]> => {
      const renewals = await api.crm.getUpcomingRenewals(days);
      // Map renewals to practices (they share many fields)
      return renewals.map(
        (r: RenewalAlert) =>
          ({
            id: r.practice_id, // Use practice_id, not alert id
            client_id: r.client_id,
            status: r.status,
            expiry_date: r.target_date,
            practice_type_code: r.alert_type,
            created_at: r.alert_date,
            updated_at: r.alert_date,
            priority: "high",
            payment_status: "pending",
          }) as Practice,
      );
    },
    staleTime: 5 * 60 * 1000,
  });
}

/**
 * Hook per dashboard stats
 */
export function useDashboardStats() {
  return useQuery({
    queryKey: ["crm", "dashboard"],
    queryFn: async () => {
      const [practiceStats, revenueGrowth, expirySummary] = await Promise.all([
        api.crm.getPracticeStats(),
        api.crm.getRevenueGrowth(),
        api.crm.getExpiryAlertsSummary(),
      ]);

      return {
        totalClients: practiceStats.total_practices,
        newThisMonth: 0, // Not available in current API
        activePractices: practiceStats.active_practices,
        overduePractices: 0, // Not available in current API
        expiryAlerts:
          expirySummary.counts.red +
          expirySummary.counts.yellow +
          expirySummary.counts.expired,
        revenue: {
          total: practiceStats.revenue.total_revenue,
          paid: practiceStats.revenue.paid_revenue,
          outstanding: practiceStats.revenue.outstanding_revenue,
        },
        byStatus: practiceStats.by_status,
        recentActivity: [], // Not available in current API
        revenueGrowth,
        expirySummary,
      };
    },
    staleTime: 2 * 60 * 1000, // 2 minutes
  });
}

/**
 * Hook per attività recenti (usando interactions)
 */
export function useRecentActivity(limit: number = 10) {
  return useQuery({
    queryKey: ["crm", "activity", limit],
    queryFn: async () => {
      const interactions = await api.crm.getInteractions({ limit });

      return interactions.map((interaction: Interaction) => ({
        id: `interaction-${interaction.id}`,
        type:
          interaction.interaction_type === "chat"
            ? "note_added"
            : interaction.interaction_type === "email"
              ? "document_uploaded"
              : "status_changed",
        description:
          interaction.summary ||
          interaction.subject ||
          `${interaction.interaction_type} interaction`,
        user: interaction.team_member,
        timestamp: interaction.created_at,
        clientId: interaction.client_id,
        practiceId: interaction.practice_id,
      }));
    },
    staleTime: 60 * 1000,
  });
}

/**
 * Hook per notifiche browser (push notifications)
 */
export function useBrowserNotifications() {
  const [permission, setPermission] =
    useState<NotificationPermission>("default");
  const [supported, setSupported] = useState(false);

  useEffect(() => {
    if (typeof window !== "undefined" && "Notification" in window) {
      setSupported(true);
      setPermission(Notification.permission);
    }
  }, []);

  const requestPermission = useCallback(async () => {
    if (!supported) return false;

    const result = await Notification.requestPermission();
    setPermission(result);
    return result === "granted";
  }, [supported]);

  const showNotification = useCallback(
    (title: string, options?: NotificationOptions) => {
      if (supported && permission === "granted") {
        return new Notification(title, {
          icon: "/favicon.ico",
          badge: "/favicon.ico",
          ...options,
        });
      }
      return null;
    },
    [supported, permission],
  );

  return {
    supported,
    permission,
    requestPermission,
    showNotification,
    isGranted: permission === "granted",
    isDenied: permission === "denied",
  };
}

export type { Notification };
export { NOTIFICATION_ICONS, NOTIFICATION_COLORS };
