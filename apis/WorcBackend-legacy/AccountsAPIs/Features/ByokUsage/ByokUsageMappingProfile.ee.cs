using AccountsAPIs.Entities;

namespace AccountsAPIs.MappingProfiles;

public class ByokUsageMappingProfile : IRegister
{
    public void Register(TypeAdapterConfig config)
    {
        config.NewConfig<ByokUsage, ExportByokUsageResponseDto>()
            .Map(dest => dest.Action, src => src.Action == ActionTypesEnum.AgentBuilding ? "Agent building" : src.Action.ToString());
    }
}
