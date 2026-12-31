namespace WorkspaceAPIs.MappingProfiles;

public class SkillFoldersTableMappingProfile : IRegister
{
    public void Register(TypeAdapterConfig config)
    {
        config.NewConfig<SkillFolder, SkillFolderDto>()
            .Ignore(dest => dest.SkillCount);
    }
}
