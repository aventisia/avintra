namespace WorkspaceAPIs.DTOs;

/// <summary>A new automation described as an ordered list of steps.</summary>
public class AutomationPlanDto
{
    [Required, StringLength(200)]
    public string Name { get; set; } = "";

    [StringLength(500)]
    public string? Description { get; set; }

    [MaxLength(50)]
    public List<AutomationInputDto>? Inputs { get; set; }

    [Required]
    public List<AutomationStepDto> Steps { get; set; } = [];

    /// <summary>Gets or sets the chat Blueprint's key; a second create with it returns the first automation.</summary>
    [StringLength(64)]
    public string? BuildKey { get; set; }
}

/// <summary>A value the Start step asks for.</summary>
public class AutomationInputDto
{
    public string Name { get; set; } = "";

    public string? Type { get; set; }

    public string? Label { get; set; }

    public bool Required { get; set; }

    public string? DefaultValue { get; set; }
}

/// <summary>One step of a plan. Its results are named &lt;Name&gt;_&lt;result&gt;.</summary>
public class AutomationStepDto
{
    public string Type { get; set; } = "";

    public string Name { get; set; } = "";

    public string? Label { get; set; }

    public JsonObject? Settings { get; set; }

    /// <summary>Gets or sets the steps a loop repeats.</summary>
    public List<AutomationStepDto>? Steps { get; set; }

    /// <summary>Gets or sets a Router's conditional branches.</summary>
    [MaxLength(20)]
    public List<AutomationBranchDto>? Branches { get; set; }

    /// <summary>Gets or sets the steps of a Router's default branch.</summary>
    public List<AutomationStepDto>? DefaultSteps { get; set; }
}

/// <summary>A Router branch and the conditions that select it.</summary>
public class AutomationBranchDto
{
    public string? Label { get; set; }

    public JsonNode? Conditions { get; set; }

    public List<AutomationStepDto>? Steps { get; set; }
}

/// <summary>Changes to an existing automation, read at <see cref="Revision"/>.</summary>
public class AutomationEditDto
{
    [Required]
    public string Revision { get; set; } = "";

    [MaxLength(100)]
    public List<AutomationOperationDto> Operations { get; set; } = [];

    [MaxLength(50)]
    public List<AutomationInputDto>? Inputs { get; set; }
}

/// <summary>
/// One edit: add, change, move, remove, addBranch or removeBranch. Add and move place a step
/// <see cref="After"/> another step, or first <see cref="Inside"/> "start", a loop or a branch.
/// </summary>
public class AutomationOperationDto
{
    public string Op { get; set; } = "";

    public string? StepId { get; set; }

    public string? After { get; set; }

    public string? Inside { get; set; }

    public string? Label { get; set; }

    public JsonObject? Settings { get; set; }

    public AutomationStepDto? Step { get; set; }

    public AutomationBranchDto? Branch { get; set; }
}

/// <summary>Brings back the automation as it was before a change.</summary>
public class AutomationRestoreDto
{
    [Required]
    public string Revision { get; set; } = "";

    public Guid RestorePointId { get; set; }
}

/// <summary>
/// A choice a person still has to make before the automation can run. A missing credential also names
/// its setting <see cref="Key"/> and the <see cref="CredentialType"/> it takes.
/// </summary>
public record AutomationSetupItemDto(
    string StepId,
    string Step,
    string Setting,
    string? Key = null,
    string? CredentialType = null);

/// <summary>Whether the signed-in user may create automations from chat, and with which models.</summary>
public record AutomationBuildAvailabilityDto(
    bool CanCreate,
    string? Reason,
    IReadOnlyList<AutomationBuildModel> Models);

/// <summary>What a create, edit or restore saved.</summary>
public class AutomationChangeDto
{
    public Guid AutomationId { get; set; }

    public Guid VersionId { get; set; }

    public int VersionNumber { get; set; }

    public string Name { get; set; } = "";

    public bool CreatedDraft { get; set; }

    public string Revision { get; set; } = "";

    public Guid? RestorePointId { get; set; }

    /// <summary>Gets or sets whether a create found that its Blueprint had already made this automation.</summary>
    public bool AlreadyBuilt { get; set; }

    public List<AutomationSetupItemDto> StillToSetUp { get; set; } = [];
}

/// <summary>An existing automation as a list of steps, with the revision an edit must quote.</summary>
public class AutomationDescriptionDto
{
    public Guid AutomationId { get; set; }

    public Guid VersionId { get; set; }

    public int VersionNumber { get; set; }

    public string Name { get; set; } = "";

    public bool IsPublished { get; set; }

    public string Revision { get; set; } = "";

    public JsonArray Inputs { get; set; } = [];

    public JsonArray Steps { get; set; } = [];
}
