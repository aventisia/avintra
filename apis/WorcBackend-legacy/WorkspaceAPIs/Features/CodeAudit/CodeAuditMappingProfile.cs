namespace WorkspaceAPIs.MappingProfiles;

public class CodeAuditMappingProfile : IRegister
{
    public void Register(TypeAdapterConfig config)
    {
        config.NewConfig<CodeAuditEntry, CodeAuditEntryDetailDto>();
        config.NewConfig<CodeAuditEntry, CodeAuditEntryCreatedDto>();
    }
}
