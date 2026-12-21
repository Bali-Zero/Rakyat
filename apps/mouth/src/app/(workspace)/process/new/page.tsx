"use client";

import React, { useState, useEffect, useRef, useMemo } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import {
  ArrowLeft,
  FolderKanban,
  Loader2,
  User,
  Search,
  Check,
  DollarSign,
  UserCheck,
  Calendar,
  ChevronDown,
  Tag,
  Users,
} from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import type {
  CreatePracticeParams,
  Client,
  FamilyMember,
} from "@/lib/api/crm/crm.types";
import * as partnersApi from "@/lib/api/partners/partners";
import { createPracticeSchema, flattenErrors } from "@/lib/api/crm/crm.schemas";
import { casesMetrics } from "@/lib/metrics/cases-metrics";
import { suggestTypes } from "@/lib/practice-type-suggest";
import { CustomTypeSuggestion } from "./CustomTypeSuggestion";
import { PortalInviteOption } from "./PortalInviteOption";
import { logger } from "@/lib/logger";
import { toError } from "@/lib/types/common";
import { useTeamMemberOptions } from "@/hooks/useTeamMembers";
import { canAssignPracticeToAnyone } from "@/lib/workspace/practice-assignment";
import { useInvalidateClient } from "@/hooks/useClientDetail";
import { ReferrerDropdown } from "@/components/partners/ReferrerDropdown";
import {
  EMPTY_INVOICE_COMPANY,
  InvoiceCompanyField,
  ambiguityFromError,
  invoiceCompanyIncomplete,
  invoiceCompanyParams,
  type InvoiceCompanyAmbiguity,
  type InvoiceCompanyValue,
} from "../InvoiceCompanyField";
import {
  EMPTY_PPH,
  PphWithholdingField,
  canSetPph,
  pphError,
  pphSelection,
  type PphValue,
} from "../PphWithholdingField";

interface ServiceItem {
  code: string;
  name: string;
  description: string | null;
  base_price: number | null;
  typical_duration_days: number | null;
  match_terms?: string[];
}

interface ServiceCategory {
  code: string;
  label: string;
  services: ServiceItem[];
}

function formatPrice(price: number): string {
  return new Intl.NumberFormat("id-ID").format(price);
}

export default function NewPracticePage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const toast = useToast();

  const [isLoading, setIsLoading] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const preselectedClientId = searchParams?.get("client_id")
    ? Number(searchParams.get("client_id"))
    : undefined;
  const invalidatePreselectedClient = useInvalidateClient(
    preselectedClientId ?? 0,
  );

  // Service catalog from backend
  const [catalog, setCatalog] = useState<ServiceCategory[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(true);

  // Team members for assignment dropdown (loaded from API)
  const { options: allTeamOptions } = useTeamMemberOptions();
  const [assignableMembers, setAssignableMembers] = useState<
    { email: string; name: string }[]
  >([]);

  // Form state
  const [selectedCategory, setSelectedCategory] = useState("");
  const [selectedServiceCode, setSelectedServiceCode] = useState("");
  const [formData, setFormData] = useState({
    notes: "",
    service_name: "",
    client_id: preselectedClientId,
    quoted_price: "",
    discount_amount: "",
    discount_reason: "",
    assigned_to: "",
    priority: "normal" as "normal" | "high" | "urgent",
    start_date: "",
    // CRIT-8 residual: partners use UUID strings now
    referrer_id: null as string | null,
    family_member_id: "" as string, // "" = for main client; otherwise the family member id as string
  });

  const [invoiceCompany, setInvoiceCompany] = useState<InvoiceCompanyValue>(
    EMPTY_INVOICE_COMPANY,
  );
  const [invoiceAmbiguity, setInvoiceAmbiguity] =
    useState<InvoiceCompanyAmbiguity | null>(null);
  const [invoiceLabel, setInvoiceLabel] = useState<string | null>(null);
  const [pph, setPph] = useState<PphValue>(EMPTY_PPH);
  const [canEditPph, setCanEditPph] = useState(false);
  const userPickedClient = useRef(false);

  useEffect(() => {
    // A chooser built for an older client/service/company must not stay actionable.
    setInvoiceAmbiguity(null);
  }, [formData.client_id, selectedServiceCode, invoiceCompany]);

  // The company belongs to the client it was prefilled or typed for: any change
  // of client (including Change, which unmounts the field) starts it empty.
  useEffect(() => {
    setInvoiceCompany(EMPTY_INVOICE_COMPANY);
    setInvoiceAmbiguity(null);
    setInvoiceLabel(null);
  }, [formData.client_id]);

  // Family members of the selected client (for dependent-KITAS etc.)
  const [familyMembers, setFamilyMembers] = useState<FamilyMember[]>([]);

  // Client Search State
  const [clientSearch, setClientSearch] = useState("");
  const [clients, setClients] = useState<Client[]>([]);
  const [selectedClient, setSelectedClient] = useState<Client | null>(null);
  // Portal invitation sent right after the case is created (consultant can untick).
  const [sendPortalInvite, setSendPortalInvite] = useState(true);
  const [portalInviteEligible, setPortalInviteEligible] = useState(false);
  const [isSearchingClients, setIsSearchingClients] = useState(false);
  const [showClientDropdown, setShowClientDropdown] = useState(false);
  const searchRef = useRef<HTMLDivElement>(null);

  const userEmail = useRef<string | null>(null);

  const servicesInCategory = useMemo(() => {
    if (!selectedCategory) return [];
    const cat = catalog.find((c) => c.code === selectedCategory);
    return cat?.services ?? [];
  }, [catalog, selectedCategory]);

  const selectedService = useMemo(() => {
    if (!selectedServiceCode) return null;
    for (const cat of catalog) {
      const svc = cat.services.find((s) => s.code === selectedServiceCode);
      if (svc) return svc;
    }
    return null;
  }, [catalog, selectedServiceCode]);

  const typeSuggestion = useMemo(
    () =>
      selectedServiceCode === "other_custom"
        ? suggestTypes(formData.notes, catalog)
        : { candidates: [], tooMany: null },
    [catalog, selectedServiceCode, formData.notes],
  );

  // Load catalog on mount
  useEffect(() => {
    const loadCatalog = async () => {
      try {
        const data = await api.crm.getPracticeTypesCatalog();
        setCatalog(data.categories);
      } catch (err) {
        logger.error(
          "Failed to load practice types catalog",
          { component: "NewProcess", action: "loadCatalog" },
          toError(err),
        );
        toast.error("Error", "Failed to load service catalog");
      } finally {
        setCatalogLoading(false);
      }
    };
    loadCatalog();
  }, []);

  // Preselect the service from `?type=` (the command palette's "New KITAS" /
  // "New PT Setup" shortcuts) once the catalog is loaded — matches either a
  // category code (e.g. "kitas") or a specific service code within one.
  useEffect(() => {
    const typeParam = searchParams?.get("type");
    if (!typeParam || catalog.length === 0) return;
    const cat = catalog.find((c) => c.code === typeParam);
    if (cat) {
      setSelectedCategory(cat.code);
      return;
    }
    const svcCat = catalog.find((c) =>
      c.services.some((s) => s.code === typeParam),
    );
    if (svcCat) {
      setSelectedCategory(svcCat.code);
      setSelectedServiceCode(typeParam);
    }
  }, [catalog, searchParams]);

  // Map API team options to the format used by the form
  const allTeamMembers = useMemo(
    () => allTeamOptions.map((o) => ({ email: o.value, name: o.label })),
    [allTeamOptions],
  );

  useEffect(() => {
    const initMetrics = async () => {
      try {
        const user = await api.getProfile();
        userEmail.current = user.email;
        casesMetrics.trackPageView("new", undefined, user.email);
        setCanEditPph(canSetPph(api.isAdmin(), user.role));
        // Admin and Board Member see all team members, others see only themselves
        if (canAssignPracticeToAnyone(api.isAdmin(), user.role)) {
          setAssignableMembers(allTeamMembers);
        } else {
          const self = allTeamMembers.find((m) => m.email === user.email);
          setAssignableMembers(self ? [self] : allTeamMembers);
          if (self) {
            setFormData((prev) => ({ ...prev, assigned_to: user.email }));
          }
        }
      } catch (err) {
        logger.error(
          "Failed to init metrics",
          { component: "NewProcess", action: "initMetrics" },
          toError(err),
        );
      }
    };
    if (allTeamMembers.length > 0) {
      initMetrics();
    }
  }, [allTeamMembers]);

  useEffect(() => {
    const preselectedId = searchParams?.get("client_id");
    if (preselectedId) {
      let cancelled = false;
      api.crm
        .getClient(Number(preselectedId))
        .then((client) => {
          // A client the user picked by hand while this loaded wins.
          if (cancelled || userPickedClient.current) return;
          setSelectedClient(client);
          setFormData((prev) => ({ ...prev, client_id: client.id }));
        })
        .catch((err) => logger.error("Failed to load preselected client", err));
      return () => {
        cancelled = true;
      };
    }
  }, [searchParams]);

  // Load family members whenever the selected client changes. Reset the
  // family_member_id selection as well, since a member from the previous
  // client must never be carried over.
  useEffect(() => {
    const cid = formData.client_id;
    if (!cid) {
      setFamilyMembers([]);
      setFormData((prev) => ({ ...prev, family_member_id: "" }));
      return;
    }
    let cancelled = false;
    api.crm
      .getFamilyMembers(cid)
      .then((members) => {
        if (!cancelled) setFamilyMembers(members);
      })
      .catch((err) => {
        if (!cancelled) {
          setFamilyMembers([]);
          logger.warn("Failed to load family members", {
            component: "NewProcess",
            action: "loadFamily",
            itemId: String(cid),
          });
        }
        void err;
      });
    setFormData((prev) => ({ ...prev, family_member_id: "" }));
    return () => {
      cancelled = true;
    };
  }, [formData.client_id]);

  useEffect(() => {
    // A list exists only for a request that succeeded for the text now in the box:
    // drop what the previous text left and ignore any response that outlives it.
    // A closed dropdown searches nothing and keeps nothing: reopening starts a new request.
    setClients([]);
    if (!clientSearch.trim() || !showClientDropdown) {
      setIsSearchingClients(false);
      return;
    }
    let cancelled = false;
    const searchClients = async () => {
      setIsSearchingClients(true);
      const apiStart = performance.now();
      try {
        const results = await api.crm.getClients({
          search: clientSearch,
          limit: 20,
        });
        const apiDuration = performance.now() - apiStart;
        casesMetrics.trackApiCall(
          "/api/crm/clients/search",
          "GET",
          true,
          apiDuration,
          undefined,
          userEmail.current || undefined,
        );
        casesMetrics.trackClientSearch(
          clientSearch,
          results.length,
          userEmail.current || undefined,
        );
        if (!cancelled) setClients(results);
      } catch (error) {
        if (cancelled) return;
        const apiDuration = performance.now() - apiStart;
        casesMetrics.trackApiCall(
          "/api/crm/clients/search",
          "GET",
          false,
          apiDuration,
          undefined,
          userEmail.current || undefined,
        );
        casesMetrics.trackError(
          "Client Search Failed",
          (error as Error).message,
          "CasesNewPage",
          undefined,
          userEmail.current || undefined,
        );
        logger.error(
          "Failed to search clients",
          { component: "NewProcess", action: "searchClients" },
          toError(error),
        );
      } finally {
        if (!cancelled) setIsSearchingClients(false);
      }
    };
    const debounce = setTimeout(searchClients, 300);
    return () => {
      cancelled = true;
      clearTimeout(debounce);
    };
  }, [clientSearch, showClientDropdown]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (searchRef.current && !searchRef.current.contains(e.target as Node)) {
        setShowClientDropdown(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowClientDropdown(false);
    };
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  const handleCategoryChange = (catCode: string) => {
    setSelectedCategory(catCode);
    setSelectedServiceCode("");
    setFormData((prev) => ({
      ...prev,
      quoted_price: "",
      discount_amount: "",
      discount_reason: "",
    }));
  };

  const handleServiceChange = (
    serviceCode: string,
    categoryCode: string = selectedCategory,
  ) => {
    setSelectedServiceCode(serviceCode);
    const cat = catalog.find((c) => c.code === categoryCode);
    const svc = cat?.services.find((s) => s.code === serviceCode);
    if (svc?.base_price) {
      setFormData((prev) => ({
        ...prev,
        quoted_price: String(svc.base_price),
        discount_amount: "",
        discount_reason: "",
      }));
    } else {
      setFormData((prev) => ({
        ...prev,
        quoted_price: "",
        discount_amount: "",
        discount_reason: "",
      }));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFieldErrors({});
    setInvoiceAmbiguity(null);
    if (invoiceCompanyIncomplete(invoiceCompany)) {
      toast.error(
        "Invoice company",
        "Enter the company name, or clear the NPWP, before creating the process.",
      );
      return;
    }
    const pphProblem = canEditPph ? pphError(pph) : null;
    if (pphProblem) {
      toast.error("PPh withholding", pphProblem);
      return;
    }

    // Service is optional at Inquiry (Ari, 2026-09-11): with no selection the
    // backend opens the process against the `open_inquiry` placeholder and
    // the team picks the real service before Waiting Documents.
    const result = createPracticeSchema.safeParse({
      client_id: formData.client_id,
      practice_type_code: selectedServiceCode || undefined,
      notes: formData.notes,
      // V8b: the service name travels only while the service is Custom.
      title:
        selectedServiceCode === "other_custom"
          ? formData.service_name
          : undefined,
      quoted_price: formData.quoted_price
        ? Number(formData.quoted_price)
        : undefined,
      discount_amount: formData.discount_amount
        ? Number(formData.discount_amount)
        : undefined,
      family_member_id: formData.family_member_id
        ? Number(formData.family_member_id)
        : undefined,
    });

    if (!result.success) {
      const errors = flattenErrors(result.error);
      setFieldErrors(errors);
      casesMetrics.trackError(
        "Validation Error",
        Object.values(errors).join(", "),
        "CasesNewPage",
        undefined,
        userEmail.current || undefined,
      );
      return;
    }

    setIsLoading(true);
    casesMetrics.trackButtonClick(
      "Create Case",
      "CasesNewPage",
      undefined,
      undefined,
      userEmail.current || undefined,
    );
    casesMetrics.startPerformanceMark("case_creation");
    const apiStart = performance.now();

    try {
      const user = await api.getProfile();

      // Duplicate check — may fail with 403 if RBAC denies access (non-admin
      // creating process for a client assigned to someone else). Skip check
      // on failure rather than blocking creation entirely. An open inquiry
      // (no service yet) has nothing to collide with, so it is skipped.
      try {
        const existingPractices = result.data.practice_type_code
          ? await api.crm.getClientPractices(result.data.client_id)
          : [];
        // A "duplicate" is the same practice_type AND the same family_member
        // target — one investor KITAS for the sponsor plus three dependent
        // KITAS (one per dependant) are four distinct processes, not four
        // duplicates. Treat NULL family_member_id as its own bucket (main
        // client) so the sponsor's own practice doesn't collide with the
        // dependents'.
        const newFamilyMemberId = result.data.family_member_id ?? null;
        const duplicateCheck = existingPractices.find(
          (p) =>
            p.practice_type_code === result.data.practice_type_code &&
            (p.family_member_id ?? null) === newFamilyMemberId &&
            !["completed", "cancelled"].includes(p.status),
        );

        if (duplicateCheck) {
          const targetLabel = duplicateCheck.family_member_name
            ? ` for ${duplicateCheck.family_member_name}`
            : "";
          toast.error(
            "Duplicate Process",
            `Client already has an active ${selectedService?.name || result.data.practice_type_code} process${targetLabel} (ID: #${duplicateCheck.id}, Status: ${duplicateCheck.status}). Complete or cancel it first.`,
          );
          casesMetrics.trackError(
            "Duplicate Process Blocked",
            `Prevented duplicate ${result.data.practice_type_code} for client ${result.data.client_id}${newFamilyMemberId ? ` / family_member ${newFamilyMemberId}` : ""}`,
            "CasesNewPage",
            duplicateCheck.id,
            user.email,
          );
          return;
        }
      } catch {
        // RBAC 403 or network error — skip duplicate check, proceed with creation
        logger.warn(
          "Duplicate check skipped — could not fetch client practices",
          {
            component: "NewProcess",
            action: "duplicateCheck",
            itemId: String(result.data.client_id),
          },
        );
      }

      const backendData = {
        client_id: result.data.client_id,
        ...(result.data.practice_type_code
          ? { practice_type_code: result.data.practice_type_code }
          : {}),
        status: "inquiry",
        priority: formData.priority,
        notes: result.data.notes,
        ...(result.data.title ? { title: result.data.title } : {}),
        ...(formData.quoted_price
          ? { quoted_price: Number(formData.quoted_price) }
          : {}),
        ...(formData.discount_amount && Number(formData.discount_amount) > 0
          ? { discount_amount: Number(formData.discount_amount) }
          : {}),
        ...(formData.discount_reason && formData.discount_reason.trim()
          ? { discount_reason: formData.discount_reason.trim() }
          : {}),
        ...(formData.assigned_to ? { assigned_to: formData.assigned_to } : {}),
        ...(formData.start_date ? { start_date: formData.start_date } : {}),
        ...(result.data.family_member_id
          ? { family_member_id: result.data.family_member_id }
          : {}),
        ...invoiceCompanyParams(invoiceCompany),
        ...(canEditPph && pphSelection(pph) ? { pph: pphSelection(pph) } : {}),
      } as CreatePracticeParams;

      const createdPractice = await api.crm.createPractice(backendData);
      let referralSaveFailed = false;

      if (formData.referrer_id != null && createdPractice?.id) {
        try {
          await partnersApi.createReferral(formData.referrer_id, {
            practice_id: createdPractice.id,
          });
        } catch (referralErr) {
          // Non-fatal: practice exists. Log but don't block user.
          logger.warn(
            "Referral row creation failed",
            { component: "NewProcess", action: "createReferral" },
            toError(referralErr),
          );
          referralSaveFailed = true;
        }
      }
      const apiDuration = performance.now() - apiStart;
      casesMetrics.trackApiCall(
        "/api/crm/practices/create",
        "POST",
        true,
        apiDuration,
        undefined,
        user.email,
      );

      const caseId = createdPractice?.id || 0;
      casesMetrics.trackCaseCreation(
        caseId,
        result.data.practice_type_code ?? "open_inquiry",
        result.data.client_id,
        user.email,
      );
      casesMetrics.endPerformanceMark("case_creation", caseId, user.email);

      let inviteNote: string | null = null;
      const inviteEmail = selectedClient?.email?.trim();
      if (
        sendPortalInvite &&
        portalInviteEligible &&
        inviteEmail &&
        selectedClient?.id &&
        createdPractice?.id
      ) {
        try {
          const { emailSent, emailError } = await api.crm.sendPortalInvite(
            selectedClient.id,
            inviteEmail,
          );
          inviteNote = emailSent
            ? null
            : `Case created, but the portal invitation email was not sent${
                emailError ? `: ${emailError}` : ""
              }. Resend it from the client card.`;
        } catch (inviteErr) {
          // Non-fatal: the case exists. The consultant can invite from the client card.
          logger.warn(
            "Portal invitation after case creation failed",
            { component: "NewProcess", action: "sendPortalInvite" },
            toError(inviteErr),
          );
          inviteNote =
            "Case created, but the portal invitation was not sent. Send it from the client card.";
        }
      }

      if (inviteNote) {
        toast.warning(inviteNote);
      }
      if (referralSaveFailed) {
        toast.warning("Case created, but the partner referral was not saved.");
      } else {
        toast.success(
          "Process Created",
          selectedService
            ? `${selectedService.name} created successfully.`
            : "Open inquiry created — pick the service before Waiting Documents.",
        );
      }
      if (preselectedClientId) {
        await invalidatePreselectedClient();
        router.push(`/clients/${preselectedClientId}?tab=process`);
      } else {
        const newId = createdPractice?.id;
        router.push(newId ? `/process/${newId}` : "/process");
      }
    } catch (error) {
      const ambiguous = ambiguityFromError(error, invoiceCompany.name.trim());
      if (ambiguous) {
        setInvoiceAmbiguity(ambiguous);
        return;
      }
      const apiDuration = performance.now() - apiStart;
      casesMetrics.trackApiCall(
        "/api/crm/practices/create",
        "POST",
        false,
        apiDuration,
        undefined,
        userEmail.current || undefined,
      );
      casesMetrics.trackError(
        "Create Case Failed",
        (error as Error).message,
        "CasesNewPage",
        undefined,
        userEmail.current || undefined,
      );
      logger.error(
        "Failed to create case",
        { component: "NewProcess", action: "createCase" },
        toError(error),
      );
      toast.error("Error", (error as Error).message);
    } finally {
      setIsLoading(false);
    }
  };

  const inputClass =
    "w-full pl-10 pr-4 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--background-elevated)] text-[var(--foreground)] placeholder:text-[var(--foreground-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/50 transition-all";
  const labelClass =
    "text-sm font-medium text-[var(--foreground)] mb-1.5 block";

  return (
    <div className="space-y-6 max-w-2xl mx-auto">
      <div className="flex items-center gap-4">
        <Link href="/process">
          <Button
            variant="ghost"
            size="icon"
            aria-label="Go back to process list"
          >
            <ArrowLeft className="w-5 h-5" />
          </Button>
        </Link>
        <div>
          <h1 className="text-2xl font-bold text-[var(--foreground)]">
            New Process
          </h1>
          <p className="text-sm text-[var(--foreground-muted)]">
            Select the service and define the details
          </p>
        </div>
      </div>

      <div className="rounded-xl border border-[var(--border)] bg-[var(--background-secondary)] p-8 shadow-sm">
        <form onSubmit={handleSubmit} className="space-y-6">
          {fieldErrors._form && (
            <div className="rounded-lg border border-[color-mix(in_srgb,var(--state-danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--state-danger)_10%,transparent)] p-4 text-sm text-[var(--state-danger)]">
              {fieldErrors._form}
            </div>
          )}

          {/* Client Selection */}
          <div className="space-y-2 relative" ref={searchRef}>
            <label className={labelClass}>
              Client <span className="text-[var(--state-danger)]">*</span>
            </label>
            {selectedClient ? (
              <div className="flex items-center justify-between p-3 rounded-lg border border-[var(--accent)]/30 bg-[var(--accent)]/10">
                <div className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-full bg-[var(--accent)]/20 flex items-center justify-center">
                    <User className="w-4 h-4 text-[var(--accent)]" />
                  </div>
                  <div>
                    <p className="text-sm font-medium text-[var(--foreground)]">
                      {selectedClient.full_name}
                    </p>
                    <p className="text-xs text-[var(--foreground-muted)]">
                      {selectedClient.email || "No email"}
                    </p>
                  </div>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={isLoading}
                  onClick={() => {
                    userPickedClient.current = true;
                    setSelectedClient(null);
                    setFormData((prev) => ({ ...prev, client_id: undefined }));
                    setClientSearch("");
                  }}
                >
                  Change
                </Button>
              </div>
            ) : (
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                <input
                  type="text"
                  value={clientSearch}
                  aria-label="Search client"
                  disabled={isLoading}
                  onChange={(e) => {
                    setClientSearch(e.target.value);
                    setShowClientDropdown(true);
                  }}
                  onFocus={() => setShowClientDropdown(true)}
                  className={inputClass}
                  placeholder="Search client by name or email..."
                />
                {isSearchingClients && (
                  <Loader2 className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 animate-spin text-[var(--foreground-muted)]" />
                )}
                {showClientDropdown && clientSearch && (
                  <div className="absolute z-10 w-full mt-1 bg-[var(--background-elevated)] border border-[var(--border)] rounded-lg shadow-lg max-h-60 overflow-y-auto">
                    {clients.length > 0 ? (
                      clients.map((client) => (
                        <button
                          key={client.id}
                          type="button"
                          disabled={isLoading}
                          onClick={() => {
                            if (isLoading) return;
                            userPickedClient.current = true;
                            setSelectedClient(client);
                            setFormData((prev) => ({
                              ...prev,
                              client_id: client.id,
                            }));
                            setShowClientDropdown(false);
                          }}
                          className="w-full text-left px-4 py-3 hover:bg-[var(--background-secondary)] transition-colors border-b border-[var(--border)] last:border-0 flex items-center justify-between group"
                        >
                          <div>
                            <p className="text-sm font-medium text-[var(--foreground)] group-hover:text-[var(--accent)] transition-colors">
                              {client.full_name}
                            </p>
                            <p className="text-xs text-[var(--foreground-muted)]">
                              {client.email ||
                                client.phone ||
                                "No contact info"}
                            </p>
                          </div>
                          {client.nationality && (
                            <span className="text-xs px-2 py-0.5 rounded bg-[var(--background)] text-[var(--foreground-muted)]">
                              {client.nationality}
                            </span>
                          )}
                        </button>
                      ))
                    ) : (
                      <div className="p-4 text-center text-sm text-[var(--foreground-muted)]">
                        {isSearchingClients
                          ? "Searching..."
                          : "No clients found"}
                      </div>
                    )}
                    {clients.length === 20 && (
                      <div className="px-4 py-2 text-xs text-[var(--foreground-muted)] border-t border-[var(--border)] bg-[var(--background-secondary)]/30">
                        Showing top 20 results. Type more to refine search.
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
            {fieldErrors.client_id && (
              <p className="text-xs text-[var(--state-danger)] mt-1">
                {fieldErrors.client_id}
              </p>
            )}
            {selectedClient?.id ? (
              <PortalInviteOption
                clientId={selectedClient.id}
                clientEmail={selectedClient.email}
                checked={sendPortalInvite}
                onCheckedChange={setSendPortalInvite}
                onEligibleChange={setPortalInviteEligible}
                disabled={isLoading}
              />
            ) : null}
          </div>

          {/* Service Selection — 2 levels */}
          <div className="space-y-4">
            <label className={labelClass}>
              Service{" "}
              <span className="text-[var(--foreground-muted)] font-normal">
                (optional at Inquiry — required before Waiting Documents)
              </span>
            </label>
            {catalogLoading ? (
              <div className="flex items-center gap-2 text-sm text-[var(--foreground-muted)] py-2">
                <Loader2 className="w-4 h-4 animate-spin" />
                Loading services...
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="relative">
                  <Tag className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                  <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)] pointer-events-none" />
                  <select
                    value={selectedCategory}
                    onChange={(e) => handleCategoryChange(e.target.value)}
                    disabled={isLoading}
                    className={`${inputClass} appearance-none cursor-pointer pr-10`}
                  >
                    <option value="">-- Select category --</option>
                    {catalog.map((cat) => (
                      <option key={cat.code} value={cat.code}>
                        {cat.label} ({cat.services.length})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="relative">
                  <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)] pointer-events-none" />
                  <select
                    value={selectedServiceCode}
                    onChange={(e) => handleServiceChange(e.target.value)}
                    disabled={!selectedCategory || isLoading}
                    className={`${inputClass} appearance-none cursor-pointer pr-10 pl-4 ${!selectedCategory ? "opacity-50 cursor-not-allowed" : ""}`}
                  >
                    <option value="">
                      {selectedCategory
                        ? "-- Select service --"
                        : "Select category first"}
                    </option>
                    {servicesInCategory.map((svc) => (
                      <option key={svc.code} value={svc.code}>
                        {svc.name}
                        {svc.base_price
                          ? ` — Rp ${formatPrice(svc.base_price)}`
                          : " — Quote"}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}

            {selectedService && (
              <div className="flex items-center gap-3 p-3 rounded-lg border border-[var(--accent)]/20 bg-[var(--accent)]/5">
                <div className="flex-1">
                  <p className="text-sm font-medium text-[var(--foreground)]">
                    {selectedService.name}
                  </p>
                  {selectedService.description && (
                    <p className="text-xs text-[var(--foreground-muted)] mt-0.5">
                      {selectedService.description}
                    </p>
                  )}
                </div>
                <div className="text-right">
                  {selectedService.base_price ? (
                    <p className="text-sm font-semibold text-[var(--accent)]">
                      Rp {formatPrice(selectedService.base_price)}
                    </p>
                  ) : (
                    <p className="text-xs text-[var(--foreground-muted)] italic">
                      Contact for quote
                    </p>
                  )}
                  {selectedService.typical_duration_days && (
                    <p className="text-xs text-[var(--foreground-muted)]">
                      ~{selectedService.typical_duration_days} days
                    </p>
                  )}
                </div>
              </div>
            )}

            {selectedServiceCode === "other_custom" && (
              <div className="space-y-2">
                <label htmlFor="service-name" className={labelClass}>
                  Service name
                </label>
                <input
                  id="service-name"
                  type="text"
                  value={formData.service_name}
                  maxLength={120}
                  disabled={isLoading}
                  aria-required
                  aria-invalid={fieldErrors.title ? true : undefined}
                  aria-describedby={
                    fieldErrors.title ? "service-name-error" : undefined
                  }
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      service_name: e.target.value,
                    }))
                  }
                  className={`${inputClass} pl-4`}
                />
                {fieldErrors.title && (
                  <p
                    id="service-name-error"
                    className="text-xs text-[var(--state-danger)]"
                  >
                    {fieldErrors.title}
                  </p>
                )}
              </div>
            )}

            <CustomTypeSuggestion
              suggestion={typeSuggestion}
              disabled={isLoading}
              onPick={(categoryCode, serviceCode) => {
                handleCategoryChange(categoryCode);
                handleServiceChange(serviceCode, categoryCode);
              }}
            />

            {!catalogLoading && !selectedServiceCode && (
              <p className="text-xs text-[var(--foreground-muted)]">
                No service selected: the process opens as an{" "}
                <span className="font-medium">open inquiry</span>. The service
                must be chosen on the process page before it can move to Waiting
                Documents.
              </p>
            )}
            {fieldErrors.practice_type_code && (
              <p className="text-xs text-[var(--state-danger)]">
                {fieldErrors.practice_type_code}
              </p>
            )}
          </div>

          {/* For Family Member (optional) — only when the client has dependents */}
          {familyMembers.length > 0 && (
            <div className="space-y-2">
              <label className={labelClass}>
                For Family Member{" "}
                <span className="text-[var(--foreground-muted)] font-normal">
                  (optional)
                </span>
              </label>
              <div className="relative">
                <Users className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)] pointer-events-none" />
                <select
                  value={formData.family_member_id}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      family_member_id: e.target.value,
                    }))
                  }
                  className={`${inputClass} appearance-none cursor-pointer pr-10`}
                >
                  <option value="">
                    Main client
                    {selectedClient ? ` (${selectedClient.full_name})` : ""}
                  </option>
                  {familyMembers.map((m) => (
                    <option key={m.id} value={String(m.id)}>
                      {m.full_name} ({m.relationship})
                    </option>
                  ))}
                </select>
              </div>
              <p className="text-xs text-[var(--foreground-muted)]">
                Pick a dependent when this process is for a spouse or child
                (e.g. dependent KITAS). Leave as main client otherwise.
              </p>
            </div>
          )}

          {formData.client_id && (
            <div className="space-y-2">
              <label className={labelClass}>
                Invoice to company{" "}
                <span className="text-[var(--foreground-muted)] font-normal">
                  (optional)
                </span>
              </label>
              <InvoiceCompanyField
                clientId={formData.client_id}
                practiceTypeCode={selectedServiceCode || undefined}
                value={invoiceCompany}
                onChange={(next) => {
                  setInvoiceAmbiguity(null);
                  setInvoiceLabel(null);
                  setInvoiceCompany(next);
                }}
                savedName={invoiceLabel}
                ambiguity={invoiceAmbiguity}
                onPickCandidate={(id, name) => {
                  setInvoiceAmbiguity(null);
                  setInvoiceLabel(name);
                  setInvoiceCompany({ companyId: id, name: "", npwp: "" });
                }}
                disabled={isLoading}
              />
            </div>
          )}

          {canEditPph && (
            <div className="space-y-2">
              <p className={labelClass}>
                PPh withholding{" "}
                <span className="text-[var(--foreground-muted)] font-normal">
                  (optional)
                </span>
              </p>
              <PphWithholdingField
                value={pph}
                onChange={setPph}
                disabled={isLoading}
              />
            </div>
          )}

          {/* Quoted Price + Assigned To */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-2">
              <label className={labelClass}>
                Quoted Price{" "}
                <span className="text-[var(--foreground-muted)] font-normal">
                  (IDR)
                </span>
              </label>
              <div className="relative">
                <DollarSign className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={formData.quoted_price}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      quoted_price: e.target.value,
                    }))
                  }
                  className={inputClass}
                  placeholder="Auto-filled from catalog"
                />
              </div>
              {formData.quoted_price && (
                <p className="text-xs text-[var(--foreground-muted)]">
                  Rp {formatPrice(Number(formData.quoted_price))}
                </p>
              )}
            </div>
            <div className="space-y-2">
              <label className={labelClass}>
                Assigned To{" "}
                <span className="text-[var(--foreground-muted)] font-normal">
                  (optional)
                </span>
              </label>
              <div className="relative">
                <UserCheck className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                <select
                  value={formData.assigned_to}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      assigned_to: e.target.value,
                    }))
                  }
                  className={`${inputClass} appearance-none cursor-pointer`}
                >
                  <option value="">— unassigned —</option>
                  {assignableMembers.map((m) => (
                    <option key={m.email} value={m.email}>
                      {m.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {/* Discount (added 2026-05-06) — fixed-IDR adjustment + optional reason.
              Surfaces in invoice PDF as "Subtotal / Discount / Total" per
              owner Q1=a, Q2=a, Q5=c. Cross-validated against quoted_price
              both client-side (Zod refine) and server-side. */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-2">
              <label className={labelClass}>
                Discount{" "}
                <span className="text-[var(--foreground-muted)] font-normal">
                  (IDR, optional)
                </span>
              </label>
              <div className="relative">
                <DollarSign className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={formData.discount_amount}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      discount_amount: e.target.value,
                    }))
                  }
                  className={inputClass}
                  placeholder="0"
                />
              </div>
              {formData.discount_amount &&
                Number(formData.discount_amount) > 0 && (
                  <p className="text-xs text-[var(--foreground-muted)]">
                    Final: Rp{" "}
                    {formatPrice(
                      Math.max(
                        0,
                        Number(formData.quoted_price || 0) -
                          Number(formData.discount_amount),
                      ),
                    )}
                  </p>
                )}
              {fieldErrors.discount_amount && (
                <p className="text-xs text-[var(--state-danger)]">
                  {fieldErrors.discount_amount}
                </p>
              )}
            </div>
            <div className="space-y-2">
              <label className={labelClass}>
                Discount Reason{" "}
                <span className="text-[var(--foreground-muted)] font-normal">
                  (optional)
                </span>
              </label>
              <input
                type="text"
                value={formData.discount_reason}
                onChange={(e) =>
                  setFormData((prev) => ({
                    ...prev,
                    discount_reason: e.target.value,
                  }))
                }
                className={inputClass}
                placeholder="e.g. Pay-in-advance, Loyalty"
                maxLength={200}
              />
            </div>
          </div>

          {/* Priority */}
          <div className="space-y-2">
            <label className={labelClass}>Priority</label>
            <div className="flex gap-2">
              {[
                {
                  value: "normal" as const,
                  label: "Normal",
                  color: "text-[var(--bz-text-secondary)]",
                  activeBg: "bg-[var(--surface-raised)]",
                  activeBorder: "border-[var(--bz-border-hover)]",
                },
                {
                  value: "high" as const,
                  label: "High",
                  color: "text-[var(--state-warning)]",
                  activeBg:
                    "bg-[color-mix(in_srgb,var(--state-warning)_20%,transparent)]",
                  activeBorder:
                    "border-[color-mix(in_srgb,var(--state-warning)_40%,transparent)]",
                },
                {
                  value: "urgent" as const,
                  label: "Urgent",
                  color: "text-[var(--state-danger)]",
                  activeBg:
                    "bg-[color-mix(in_srgb,var(--state-danger)_20%,transparent)]",
                  activeBorder:
                    "border-[color-mix(in_srgb,var(--state-danger)_40%,transparent)]",
                },
              ].map((p) => (
                <button
                  key={p.value}
                  type="button"
                  onClick={() =>
                    setFormData((prev) => ({ ...prev, priority: p.value }))
                  }
                  className={`flex-1 py-2 rounded-lg border text-sm font-medium transition-colors ${
                    formData.priority === p.value
                      ? `${p.activeBg} ${p.activeBorder} ${p.color}`
                      : "border-[var(--border)] bg-[var(--background-elevated)] text-[var(--foreground-muted)] hover:border-[var(--border)] hover:text-[var(--foreground)]"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          {/* Start Date */}
          <div className="space-y-2">
            <label className={labelClass}>
              Start Date{" "}
              <span className="text-[var(--foreground-muted)] font-normal">
                (optional)
              </span>
            </label>
            <div className="relative">
              <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
              <input
                type="date"
                value={formData.start_date}
                onChange={(e) =>
                  setFormData((prev) => ({
                    ...prev,
                    start_date: e.target.value,
                  }))
                }
                className="w-full pl-10 pr-4 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--background-elevated)] text-[var(--foreground)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/50 transition-all"
              />
            </div>
          </div>

          {/* Referrer (Partner) */}
          <div className="space-y-2">
            <label className={labelClass}>
              Referrer{" "}
              <span className="text-[var(--foreground-muted)] font-normal">
                (optional)
              </span>
            </label>
            <ReferrerDropdown
              value={formData.referrer_id}
              onChange={(id) =>
                setFormData((prev) => ({ ...prev, referrer_id: id }))
              }
              className="w-full"
            />
          </div>

          {/* Notes */}
          <div className="space-y-2">
            <label className={labelClass}>Notes</label>
            <div className="relative">
              <FolderKanban className="absolute left-3 top-3 w-4 h-4 text-[var(--foreground-muted)]" />
              <textarea
                value={formData.notes}
                onChange={(e) =>
                  setFormData((prev) => ({ ...prev, notes: e.target.value }))
                }
                className="w-full pl-10 pr-4 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--background-elevated)] text-[var(--foreground)] placeholder:text-[var(--foreground-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/50 transition-all resize-none"
                placeholder="Special requirements, client requests, internal notes..."
                rows={3}
              />
            </div>
          </div>

          <div className="pt-4 flex justify-end gap-3 border-t border-[var(--border)]">
            <Link href="/process">
              <Button variant="outline" type="button" disabled={isLoading}>
                Cancel
              </Button>
            </Link>
            <Button
              className="bg-[var(--accent)] hover:bg-[var(--accent)]/90 text-white min-w-[120px]"
              type="submit"
              disabled={
                isLoading || !formData.client_id || !selectedServiceCode
              }
            >
              {isLoading ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <>
                  <Check className="w-4 h-4 mr-2" />
                  Create Process
                </>
              )}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
