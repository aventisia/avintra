namespace WorkspaceAPIs.Services;

/// <summary>Builds and changes automations from a description of their steps.</summary>
public interface IAutomationBuilderService
{
    /// <summary>Lists the steps chat may use, besides connector actions.</summary>
    ServiceResponse<IReadOnlyList<AutomationStepDefinition>> GetStepTypes();

    /// <summary>Searches connector actions by words.</summary>
    ServiceResponse<IReadOnlyList<AutomationConnectorAction>> SearchActions(string? search);

    /// <summary>Retrieves a connector action's settings and results.</summary>
    ServiceResponse<AutomationStepDefinition> GetAction(string? name);

    /// <summary>Tells whether the caller may create automations from chat.</summary>
    ServiceResponse<AutomationBuildAvailabilityDto> GetAvailability();

    /// <summary>Lists what a person still has to set up in an automation.</summary>
    Task<ServiceResponse<AutomationChangeDto>> GetSetupAsync(Guid automationId);

    /// <summary>Describes an automation as a list of steps.</summary>
    Task<ServiceResponse<AutomationDescriptionDto>> DescribeAsync(Guid automationId);

    /// <summary>Creates an automation from a plan.</summary>
    Task<ServiceResponse<AutomationChangeDto>> CreateAsync(AutomationPlanDto plan);

    /// <summary>Changes the steps of an automation.</summary>
    Task<ServiceResponse<AutomationChangeDto>> EditAsync(Guid automationId, AutomationEditDto edit);

    /// <summary>Brings back an automation as it was before a change.</summary>
    Task<ServiceResponse<AutomationChangeDto>> RestoreAsync(Guid automationId, AutomationRestoreDto restore);
}
