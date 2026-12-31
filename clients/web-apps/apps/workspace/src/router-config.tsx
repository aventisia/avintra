import { NotFoundPage } from "@avplatform/layout";
import { Navigate, RouteObject, createBrowserRouter } from "react-router-dom";

import { NOTIFICATIONS_ROUTE } from "@/react-toolkit/features/unread-notifications/constants/constants";

import { AppErrorPage } from "./components/layout/AppErrorPage";
import { AppLayout } from "./components/layout/AppLayout";
import { AppRedirectPage } from "./components/layout/AppRedirectPage";
import { ConfigureLayout } from "./features/02-configure/ConfigureLayout";
import { SkillScopeProvider } from "./features/02-configure/skill-registry/contexts/skill-scope.context";
import { ConversationsTable } from "./features/03-orchestrator/conversations-table/components/ConversationsTable";
import Chat from "./features/04-assist/my-chats/components/ChatSection";
import { DESKTOP_DOWNLOAD_ROUTE } from "./features/desktop-download";
import { HOME_CHAT_CONVERSATION_ROUTE, HOME_CHAT_SHARED_ROUTE } from "./features/home-chat";
import { FlowsPage } from "./pages/01-build/FlowsPage";
import { FolderFlowsPage } from "./pages/01-build/FolderFlowsPage";
import { LibraryPage } from "./pages/01-build/LibraryPage";
import { ConfigStorePage } from "./pages/02-configure/ConfigStorePage";
import { OAuthCallbackPage } from "./pages/02-configure/OAuthCallbackPage";
import { VaultCredentialPage } from "./pages/02-configure/VaultCredentialPage";
import { KnowledgeBaseDetailsPage } from "./pages/02-configure/knowledge-bases/KnowledgeBaseDetailsPage";
import { KnowledgeBasePage } from "./pages/02-configure/knowledge-bases/KnowledgeBasePage";
import { QueueWorkItemDetailPage } from "./pages/02-configure/queues/QueueWorkItemDetailPage";
import { QueuesPage } from "./pages/02-configure/queues/QueuesPage";
import { QueuesWorkItemsPage } from "./pages/02-configure/queues/QueuesWorkItemsPage";
import { SkillFolderPage } from "./pages/02-configure/skill-registry/SkillFolderPage";
import { SkillDetailsPage } from "./pages/02-configure/skill-registry/SkillsDetailsPage";
import { SkillPage } from "./pages/02-configure/skill-registry/SkillsPage";
import { ToolDetailsPage } from "./pages/02-configure/tools/ToolDetailsPage";
import { ToolsPage } from "./pages/02-configure/tools/ToolsPage";
import { EmailTriggerPage } from "./pages/02-configure/triggers/EmailTriggerPage";
import { MessageTriggerPage } from "./pages/02-configure/triggers/MessageTriggerPage";
import { TimeTriggerPage } from "./pages/02-configure/triggers/TimeTriggerPage";
import { WebhookTriggerPage } from "./pages/02-configure/triggers/WebhookTriggerPage";
import { AiGovernancePage } from "./pages/03-orchestrator/AiGovernancePage";
import { ApiKeysPage } from "./pages/03-orchestrator/ApiKeysPage";
import { JobsPage } from "./pages/03-orchestrator/JobsPage";
import { MachinesPage } from "./pages/03-orchestrator/MachinesPage";
import { PublishedAgentsPage } from "./pages/03-orchestrator/PublishedAgentsPage";
import { ConversationDetailsPage } from "./pages/03-orchestrator/conversations/ConversationDetailsPage";
import { MyChatsPage } from "./pages/04-assist/MyChatsPage";
import { MyQueuePage } from "./pages/04-assist/MyQueuePage";
import { VoicePage } from "./pages/04-assist/VoicePage";
import { WorkspaceChatArtifactsPage } from "./pages/04-assist/WorkspaceChatArtifactsPage";
import { AchievesPage } from "./pages/05-tenant-admin/AchievesPage";
import { CodeAuditPage } from "./pages/05-tenant-admin/CodeAuditPage";
import { CreditsUsagePage } from "./pages/05-tenant-admin/CreditsUsagePage";
import { AppIntegrationsPage } from "./pages/05-tenant-admin/IntegrationsPage";
import { ModelProviderDetailPage } from "./pages/05-tenant-admin/ModelProviderDetailPage";
import { ModelProvidersPage } from "./pages/05-tenant-admin/ModelProvidersPage";
import { NotificationsPage } from "./pages/05-tenant-admin/NotificationsPage";
import { PreferencesPage } from "./pages/05-tenant-admin/PreferencesPage";
import { SpacesPage } from "./pages/05-tenant-admin/SpacesPage";
import SupportTicketV2DetailPage from "./pages/05-tenant-admin/SupportTicketV2DetailPage";
import SupportTicketsV2Page from "./pages/05-tenant-admin/SupportTicketsV2Page";
import { TelephonyProviderDetailPage } from "./pages/05-tenant-admin/TelephonyProviderDetailPage";
import { TenantPage } from "./pages/05-tenant-admin/TenantPage";
import { TenantSkillsLibraryPage } from "./pages/05-tenant-admin/TenantSkillsLibraryPage";
import { TenantTemplatesApprovalPage } from "./pages/05-tenant-admin/TenantTemplatesApprovalPage";
import { TenantToolsLibraryPage } from "./pages/05-tenant-admin/TenantToolsLibraryPage";
import { TenantVaultCredentialsPage } from "./pages/05-tenant-admin/TenantVaultCredentialsPage";
import { TenantVoicePage } from "./pages/05-tenant-admin/TenantVoicePage";
import { UsersPage } from "./pages/05-tenant-admin/UsersPage";
import { VoiceTelephonyPage } from "./pages/05-tenant-admin/VoiceTelephonyPage";
import { CreditPlansPage } from "./pages/06-super-admin/CreditPlansPage";
import { PlatformSkillsLibraryPage } from "./pages/06-super-admin/PlatformSkillsLibraryPage.ee";
import { PlatformToolsLibraryPage } from "./pages/06-super-admin/PlatformToolsLibraryPage.ee";
import { PlatformVaultCredentialsPage } from "./pages/06-super-admin/PlatformVaultCredentialsPage.ee";
import { PublicTemplatesApprovalPage } from "./pages/06-super-admin/PublicTemplatesApprovalPage";
import { SaNotificationsPage } from "./pages/06-super-admin/SaNotificationsPage";
import SaSupportTicketDetailPage from "./pages/06-super-admin/SaSupportTicketDetailPage";
import SaSupportTicketsPage from "./pages/06-super-admin/SaSupportTicketsPage";
import { SubscriptionPlansPage } from "./pages/06-super-admin/SubscriptionPlansPage";
import { TenantPublishedAgentsPage } from "./pages/06-super-admin/TenantPublishedAgentsPage";
import { TenantsPage } from "./pages/06-super-admin/TenantsPage";
import { DesktopDownloadPage } from "./pages/DesktopDownloadPage";
import { HomeChatPage } from "./pages/HomeChatPage";
import { MyNotificationsPage } from "./pages/MyNotificationsPage";
import { SharedArtifactPage } from "./pages/SharedArtifactPage";
import { SharedChatPage } from "./pages/SharedChatPage";

const routerConfig: RouteObject[] = [
  {
    path: "/",
    element: <AppLayout />,
    errorElement: <AppErrorPage />,
    children: [
      { index: true, element: <HomeChatPage />, handle: { fullBleed: true } },
      {
        path: `${HOME_CHAT_CONVERSATION_ROUTE}/:conversationId`,
        element: <HomeChatPage />,
        handle: { fullBleed: true },
      },
      {
        path: `${HOME_CHAT_SHARED_ROUTE}/:shareToken`,
        element: <SharedChatPage />,
        handle: { fullBleed: true },
      },
      {
        path: `${HOME_CHAT_SHARED_ROUTE}/file/:shareToken`,
        element: <SharedArtifactPage />,
        handle: { fullBleed: true },
      },
      {
        path: DESKTOP_DOWNLOAD_ROUTE,
        element: <DesktopDownloadPage />,
      },
      {
        path: NOTIFICATIONS_ROUTE,
        element: <MyNotificationsPage />,
      },
      // build section
      {
        path: "/agents",
        element: <FlowsPage />,
      },
      {
        path: "/agents/folders/:folderId",
        element: <FolderFlowsPage />,
      },
      {
        path: "/library",
        element: <LibraryPage />,
      },
      {
        path: "/queues",
        element: <MyQueuePage />,
      },
      // configure section
      {
        path: "/configure",
        element: <ConfigureLayout />,
        children: [
          {
            index: true,
            element: <Navigate to="queues" replace />,
          },
          {
            path: "queues",
            element: <QueuesPage />,
          },
          {
            path: "queues/work-items/:qid",
            element: <QueuesWorkItemsPage />,
          },
          {
            path: "queues/work-items/:qid/wid/:wid",
            element: <QueueWorkItemDetailPage />,
          },
          {
            path: "triggers",
            children: [
              {
                index: true,
                element: <Navigate to="time" replace />,
              },
              {
                path: "time",
                element: <TimeTriggerPage />,
              },
              {
                path: "email",
                element: <EmailTriggerPage />,
              },
              {
                path: "message",
                element: <MessageTriggerPage />,
              },
              {
                path: "webhook",
                element: <WebhookTriggerPage />,
              },
            ],
          },
          {
            path: "configstore",
            element: <ConfigStorePage />,
          },
          {
            path: "vault",
            element: <VaultCredentialPage />,
          },
          {
            path: "knowledge-base",
            children: [
              {
                index: true,
                element: <KnowledgeBasePage />,
              },
              {
                path: ":id",
                element: <KnowledgeBaseDetailsPage />,
              },
            ],
          },
          {
            path: "skill-registry",
            children: [
              {
                index: true,
                element: <SkillPage />,
              },
              {
                path: "folders/:folderId",
                element: <SkillFolderPage />,
              },
              {
                path: ":id",
                element: <SkillDetailsPage />,
              },
            ],
          },
          {
            path: "tools",
            children: [
              {
                index: true,
                element: <ToolsPage />,
              },
              {
                path: ":id",
                element: <ToolDetailsPage />,
              },
            ],
          },
        ],
      },
      // orchestrator section
      {
        path: "/orchestrator",
        children: [
          {
            index: true,
            element: <Navigate to="published-agents" replace />,
          },
          {
            path: "published-agents",
            element: <PublishedAgentsPage />,
          },
          {
            path: "agent-risk-registry",
            element: <AiGovernancePage />,
          },
          {
            path: "machines",
            element: <MachinesPage />,
          },
          {
            path: "jobs",
            element: <JobsPage />,
          },
          {
            path: "api-keys",
            element: <ApiKeysPage />,
          },
          {
            path: "conversations",
            children: [
              {
                index: true,
                element: <ConversationsTable />,
              },
              {
                path: ":id",
                element: <ConversationDetailsPage />,
              },
            ],
          },
        ],
      },
      // assist section
      {
        path: "/assist",
        children: [
          {
            index: true,
            element: <Navigate to="agents" replace />,
          },
          {
            path: "agents",
            element: <Navigate to="/agents" replace />,
          },
          {
            path: "artifacts",
            element: <WorkspaceChatArtifactsPage />,
          },
          {
            path: "voice",
            element: <VoicePage />,
          },
          {
            path: "voice/:flowVersionId",
            element: <VoicePage />,
          },
        ],
      },
      // tenantAdmin section
      {
        path: "/tenant",
        children: [
          {
            index: true,
            element: <Navigate to="overview" replace />,
          },
          {
            path: "overview",
            element: <TenantPage />,
          },
          {
            path: "preferences",
            element: <PreferencesPage />, // Only applicabe in case of enterprise deployment
          },
          {
            path: "users",
            element: <UsersPage />,
          },
          {
            path: "spaces",
            element: <SpacesPage />,
          },
          {
            path: "notifications",
            element: <NotificationsPage />,
          },
          {
            path: "integrations",
            element: <AppIntegrationsPage />,
          },
          {
            path: "model-providers",
            element: <ModelProvidersPage />,
          },
          {
            path: "model-providers/:provider",
            element: <ModelProviderDetailPage />,
          },
          {
            path: "code-audit",
            element: <CodeAuditPage />,
          },
          {
            path: "voice",
            element: <TenantVoicePage />,
          },
          {
            path: "credentials",
            element: <TenantVaultCredentialsPage />,
          },
          {
            path: "skills-library",
            children: [
              {
                index: true,
                element: <TenantSkillsLibraryPage />,
              },
              {
                path: "folders/:folderId",
                element: (
                  <SkillScopeProvider scope="tenant">
                    <SkillFolderPage />
                  </SkillScopeProvider>
                ),
              },
              {
                path: ":id",
                element: (
                  <SkillScopeProvider scope="tenant">
                    <SkillDetailsPage />
                  </SkillScopeProvider>
                ),
              },
            ],
          },
          {
            path: "telephony",
            element: <VoiceTelephonyPage />,
          },
          {
            path: "telephony/:provider",
            element: <TelephonyProviderDetailPage />,
          },
          {
            path: "tools-library",
            children: [
              {
                index: true,
                element: <TenantToolsLibraryPage />,
              },
              {
                path: ":id",
                element: (
                  <ToolDetailsPage
                    backPath="/tenant/tools-library"
                    backLabel="Tool library"
                    manageConnectors={false}
                    stateMode="tenant"
                  />
                ),
              },
            ],
          },
          {
            path: "usage",
            element: <CreditsUsagePage />,
          },
          {
            path: "archive",
            element: <AchievesPage />,
          },
          {
            path: "approvals",
            element: <TenantTemplatesApprovalPage />,
          },
          {
            path: "support",
            children: [
              {
                index: true,
                element: <Navigate to="tickets" replace />,
              },
              {
                path: "tickets",
                element: <SupportTicketsV2Page />,
              },
              {
                path: "tickets/:id",
                element: <SupportTicketV2DetailPage />,
              },
            ],
          },
        ],
      },
      // superAdmin section
      {
        path: "/sa",
        children: [
          {
            path: "tenants",
            element: <TenantsPage />,
          },
          {
            path: "tenants/:tid",
            element: <TenantPublishedAgentsPage />,
          },
          {
            path: "subscription-plans",
            element: <SubscriptionPlansPage />,
          },
          {
            path: "credit-plans",
            element: <CreditPlansPage />,
          },
          {
            path: "approvals",
            element: <PublicTemplatesApprovalPage />,
          },
          {
            path: "notifications",
            element: <SaNotificationsPage />,
          },
          {
            path: "credentials",
            element: <PlatformVaultCredentialsPage />,
          },
          {
            path: "tools-library",
            children: [
              {
                index: true,
                element: <PlatformToolsLibraryPage />,
              },
              {
                path: ":id",
                element: (
                  <ToolDetailsPage
                    backPath="/sa/tools-library"
                    backLabel="Tool library"
                    manageConnectors={false}
                    stateMode="platform"
                  />
                ),
              },
            ],
          },
          {
            path: "skills-library",
            children: [
              {
                index: true,
                element: <PlatformSkillsLibraryPage />,
              },
              {
                path: "folders/:folderId",
                element: (
                  <SkillScopeProvider scope="platform">
                    <SkillFolderPage />
                  </SkillScopeProvider>
                ),
              },
              {
                path: ":id",
                element: (
                  <SkillScopeProvider scope="platform">
                    <SkillDetailsPage />
                  </SkillScopeProvider>
                ),
              },
            ],
          },
          {
            path: "support",
            children: [
              {
                index: true,
                element: <Navigate to="tickets" replace />,
              },
              {
                path: "tickets",
                element: <SaSupportTicketsPage />,
              },
              {
                path: "tickets/:id",
                element: <SaSupportTicketDetailPage />,
              },
            ],
          },
        ],
      },
      {
        path: "/page-not-found",
        element: <NotFoundPage />,
      },
      {
        path: "/*",
        element: <NotFoundPage />,
      },
    ],
  },
  {
    path: "/configure/vault/oauth-callback",
    element: <OAuthCallbackPage />,
    errorElement: <AppErrorPage />,
  },
  {
    path: "/redirect",
    element: <AppRedirectPage />,
    errorElement: <AppErrorPage />,
  },
  {
    path: "/external/chats",
    element: <MyChatsPage mode="popover" />,
    children: [
      {
        path: ":flowVersionId",
        element: <Chat mode="popover" />, // new chat
      },
      {
        path: ":flowVersionId/:conversationId",
        element: <Chat mode="popover" />, // existing chat
      },
    ],
  },
  ...(import.meta.env.DEV
    ? [
        {
          path: "/dev/chat-lab",
          lazy: async () => ({ Component: (await import("./pages/dev/ChatLabPage")).ChatLabPage }),
        },
      ]
    : []),
];

export const router = createBrowserRouter(routerConfig, {
  basename: import.meta.env.BASE_URL,
});
