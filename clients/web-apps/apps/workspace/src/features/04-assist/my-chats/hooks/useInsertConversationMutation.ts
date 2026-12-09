import { toast } from "@avplatform/ui/sonner";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { insertConversation } from "../apis/assist-conversations-apis";
import { EXTERNAL_CHATS_BASE } from "../constants/external-chats-route.constant";

export const useInsertConversationMutation = () => {
  const queryClient = useQueryClient();

  const navigate = useNavigate();

  return useMutation({
    mutationFn: insertConversation,

    onSuccess: (response) => {
      navigate(`${EXTERNAL_CHATS_BASE}/${response.data.flowVersionId}/${response.data.id}`);

      queryClient.invalidateQueries({ queryKey: ["chat-agents", "active"] });
    },

    onError: (error) => {
      toast.error(error?.toString() ?? "Something went wrong.");
    },
  });
};
