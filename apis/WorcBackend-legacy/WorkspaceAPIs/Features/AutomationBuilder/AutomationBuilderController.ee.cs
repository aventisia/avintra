namespace WorkspaceAPIs.Controllers;

/// <summary>Builds and changes automations from a description of their steps.</summary>
[Route("automation-builder")]
[ApiController]
[Authorize]
public class AutomationBuilderController : BaseApiController
{
    private readonly IAutomationBuilderService _automationBuilderService;

    public AutomationBuilderController(IAutomationBuilderService automationBuilderService) =>
        _automationBuilderService = automationBuilderService;

    /// <summary>Lists the steps chat may use, besides connector actions.</summary>
    [HttpGet("steps")]
    public ActionResult GetStepTypes() => ResultHelper(_automationBuilderService.GetStepTypes());

    /// <summary>Searches connector actions by words.</summary>
    [HttpGet("actions")]
    public ActionResult SearchActions([FromQuery] string? search) =>
        ResultHelper(_automationBuilderService.SearchActions(search));

    /// <summary>Retrieves a connector action's settings and results.</summary>
    [HttpGet("action")]
    public ActionResult GetAction([FromQuery] string? name) =>
        ResultHelper(_automationBuilderService.GetAction(name));

    /// <summary>Tells whether the caller may create automations from chat.</summary>
    [HttpGet("availability")]
    public ActionResult GetAvailability() => ResultHelper(_automationBuilderService.GetAvailability());

    /// <summary>Lists what a person still has to set up in an automation.</summary>
    [HttpGet("{automationId:guid}/setup")]
    public async Task<ActionResult> GetSetup(Guid automationId) =>
        ResultHelper(await _automationBuilderService.GetSetupAsync(automationId));

    /// <summary>Describes an automation as a list of steps.</summary>
    [HttpGet("{automationId:guid}")]
    public async Task<ActionResult> Describe(Guid automationId) =>
        ResultHelper(await _automationBuilderService.DescribeAsync(automationId));

    /// <summary>Creates an automation from a plan.</summary>
    [HttpPost]
    public async Task<ActionResult> Create([FromBody] AutomationPlanDto plan) =>
        ResultHelper(await _automationBuilderService.CreateAsync(plan));

    /// <summary>Changes the steps of an automation.</summary>
    [HttpPost("{automationId:guid}/edit")]
    public async Task<ActionResult> Edit(Guid automationId, [FromBody] AutomationEditDto edit) =>
        ResultHelper(await _automationBuilderService.EditAsync(automationId, edit));

    /// <summary>Brings back an automation as it was before a change.</summary>
    [HttpPost("{automationId:guid}/restore")]
    public async Task<ActionResult> Restore(Guid automationId, [FromBody] AutomationRestoreDto restore) =>
        ResultHelper(await _automationBuilderService.RestoreAsync(automationId, restore));
}
