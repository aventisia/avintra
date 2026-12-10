namespace WorkspaceAPIs.MappingProfiles
{
     /// <summary>
     /// Mapping profile for Conversation and related DTOs using Mapster.
     /// </summary>
     public class ConversationMappingProfile : IRegister
     {
          public void Register(TypeAdapterConfig config)
          {
               config.NewConfig<Conversation, ConversationDto>()
                    .Map(dest => dest.UserId, src => src.UserId)
                    .Map(dest => dest.FlowVersionId, src => src.FlowVersionId)
                    .Map(dest => dest.Title, src => ConversationTitle(src))
                    .Map(dest => dest.Status, src => src.Status)
                    .Map(dest => dest.IsShared, src => src.ShareToken != null);

               config.NewConfig<ConversationDto, Conversation>()
                   .Ignore(dest => dest.Id)
                   .Ignore(dest => dest.CreatedByUserId)
                   .Ignore(dest => dest.CreatedOn)
                   .Ignore(dest => dest.LastModifiedByUserId)
                   .Ignore(dest => dest.LastModifiedOn)
                   .Ignore(dest => dest.TenantId)
                   .Ignore(dest => dest.Channel)
                   .Ignore(dest => dest.Title)
                   .Ignore(dest => dest.Status)
                   .IgnoreNullValues(true);
          }

          private static string ConversationTitle(Conversation conversation)
          {
               if (conversation.FlowVersionId == null)
               {
                    return conversation.Title ?? string.Empty;
               }

               var content = ConversationRedactionHelpers.Visible(conversation.Messages)
                    .OrderByDescending(message => message.CreatedOn)
                    .Select(message => message.Content)
                    .FirstOrDefault();

               return ConversationHelpers.BuildConversationTitle(
                    conversation.FlowVersionId,
                    conversation.FlowVersion?.Flow?.Type,
                    conversation.FlowVersion?.Flow?.Name,
                    conversation.Title,
                    content);
          }
     }
}
