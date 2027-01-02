import { type ChatBuildResult, type ChatSetupItem } from "@avplatform/chat";
import { Button, buttonVariants } from "@avplatform/ui/buttons";
import { CredentialPicker } from "@avplatform/ui/credential-picker";
import { useCrudDialogUrlState } from "@avplatform/ui/crud-dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type AxiosError } from "axios";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import { getAgentBuilderLink } from "@/features/01-build/flows-table/utils/agent-attributes.util";
import { useTriggerPrefillStore } from "@/features/02-configure/triggers/stores/trigger-prefill-store";
import {
  CredentialTypeIcon,
  getVaultCredentialSelectOptions,
} from "@/features/02-configure/vault-credentials";
import { useCurrentSpaceStore } from "@/stores/current-space-store";
import { useEnvironmentStore } from "@/stores/environment-store";

import {
  type AutomationSetup,
  getAutomationSetup,
  setAutomationSetting,
} from "../apis/automation-builder.apis";
import {
  AUTOMATION_CREDENTIALS_QUERY_KEY,
  AUTOMATION_SETUP_QUERY_KEY,
} from "../constants/automation-build.constant";

const CredentialSetting = ({ item, setup }: { item: ChatSetupItem; setup: AutomationSetup }) => {
  const queryClient = useQueryClient();
  const env = useEnvironmentStore((state) => state.env);
  const spaceId = useCurrentSpaceStore((state) => state.currentSpace?.id);
  // IMPORTANT NOTE: as in Studio, a Microsoft 365 field also takes app-only credentials.
  const applicationAccess = item.key === "__CredentialName__M365";
  const credentials = useQuery({
    queryKey: [
      ...AUTOMATION_CREDENTIALS_QUERY_KEY,
      env,
      spaceId,
      item.credentialType,
      applicationAccess,
    ],
    queryFn: () =>
      getVaultCredentialSelectOptions(item.credentialType!, applicationAccess).then(
        (res) => res.data,
      ),
  });
  const fill = useMutation({
    mutationFn: (credential: string) =>
      setAutomationSetting(setup.automationId, setup.revision, item.stepId, item.key!, credential),
    onError: () => toast.error("Couldn't set the credential. Open it in Studio instead."),
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey: [...AUTOMATION_SETUP_QUERY_KEY, setup.automationId],
      }),
  });

  return (
    <CredentialPicker
      value={fill.isPending ? fill.variables : undefined}
      onValueChange={(credential) => fill.mutate(credential)}
      options={credentials.data ?? []}
      onRefresh={() => void credentials.refetch()}
      isLoading={credentials.isLoading}
      disabled={fill.isPending}
      placeholder="Pick a credential"
      size="sm"
      className="w-56"
      ariaLabel={`${item.step}: ${item.setting}`}
      optionIcon={(option) => <CredentialTypeIcon type={option.type} />}
    />
  );
};

/** The automation a Create click made: what is left to set up, and where to open it. */
export const HomeChatBuildResult = ({ result }: { result: ChatBuildResult }) => {
  const env = useEnvironmentStore((state) => state.env);
  const { openCrudDialog } = useCrudDialogUrlState();
  const setPrefill = useTriggerPrefillStore((state) => state.setPrefill);
  const setup = useQuery({
    queryKey: [...AUTOMATION_SETUP_QUERY_KEY, result.automationId],
    queryFn: () => getAutomationSetup(result.automationId),
    retry: false,
  });
  const { href, isExternal } = getAgentBuilderLink(result.automationId);
  const items = setup.data?.stillToSetUp ?? [];
  const trigger = env === "prod" ? null : result.trigger;

  const openTrigger = () => {
    if (!setup.data || !trigger) return;
    const rowId = window.crypto.randomUUID();
    setPrefill({
      rowId,
      agent: {
        id: setup.data.versionId,
        name: setup.data.name,
        versionNumber: setup.data.versionNumber,
      },
      schedule: trigger.type === "schedule" ? trigger : undefined,
    });
    openCrudDialog({
      entity: trigger.type === "schedule" ? "timeTrigger" : "webhookTrigger",
      crudAction: "create",
      rowId,
    });
  };

  return (
    <section
      aria-label={`Automation: ${result.name}`}
      className="my-3 rounded-xl border border-line bg-surface dark:bg-fill/40"
    >
      <div className="border-b border-line px-4 py-3">
        <p className="text-xs font-medium text-muted-foreground">Automation, not published</p>
        <h3 className="text-[0.9375rem] font-medium leading-6 text-ink">
          {setup.data?.name ?? result.name}
        </h3>
      </div>
      {setup.isError ? (
        <p className="px-4 py-3 text-sm text-muted-foreground">
          {[403, 404].includes((setup.error as AxiosError).response?.status ?? 0)
            ? "This automation can't be read any more. It may have been deleted or moved."
            : "Couldn't check this automation. Reload to try again."}
        </p>
      ) : (
        <>
          <div className="px-4 py-3 text-sm">
            {setup.isLoading ? (
              <p className="text-muted-foreground">Checking what is left to set up…</p>
            ) : items.length === 0 && !trigger ? (
              <p className="text-muted-foreground">Nothing left to set up.</p>
            ) : (
              <>
                <p className="font-medium text-ink">Still to set up</p>
                <ul className="mt-1 divide-y divide-line">
                  {items.map((item) => (
                    <li
                      key={`${item.stepId}-${item.setting}`}
                      className="flex flex-wrap items-center justify-between gap-2 py-2"
                    >
                      <span className="text-ink-2">
                        {item.step}: {item.setting}
                      </span>
                      {item.key && item.credentialType ? (
                        <CredentialSetting item={item} setup={setup.data!} />
                      ) : (
                        <span className="text-muted-foreground">Set in Studio</span>
                      )}
                    </li>
                  ))}
                  {trigger && (
                    <li className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <span className="text-ink-2">
                        {trigger.type === "schedule" ? "Schedule" : "Webhook"}
                      </span>
                      <Button variant="outline" size="sm" onClick={openTrigger}>
                        {trigger.type === "schedule" ? "Set schedule" : "Set webhook"}
                      </Button>
                    </li>
                  )}
                </ul>
              </>
            )}
          </div>
          <div className="border-t border-line px-4 py-3">
            {isExternal ? (
              <a href={href} className={buttonVariants({ variant: "outline", size: "sm" })}>
                Open in Studio
              </a>
            ) : (
              <Link to={href} className={buttonVariants({ variant: "outline", size: "sm" })}>
                Open in Studio
              </Link>
            )}
          </div>
        </>
      )}
    </section>
  );
};
