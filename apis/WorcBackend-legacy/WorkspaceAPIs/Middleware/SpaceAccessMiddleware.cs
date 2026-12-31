namespace WorkspaceAPIs.Middleware;

public class SpaceAccessMiddleware
{
    private readonly RequestDelegate _next;

    public SpaceAccessMiddleware(RequestDelegate next)
    {
        _next = next;
    }

    // IMPORTANT NOTE: the X-Space-Id header and spid claim are client-selectable, so a non-central
    // space is honored only after Accounts confirms the signed-in caller belongs to it.
    public async Task InvokeAsync(
        HttpContext context,
        ICurrentTenantService currentTenantService)
    {
        var currentSpaceId = currentTenantService.CurrentSpaceId;
        if (currentSpaceId != Guid.Empty &&
            context.User.Identity?.IsAuthenticated == true &&
            context.User.Identity.AuthenticationType != AllowVoiceWorkerAttribute.Scheme)
        {
            bool isMember;
            try
            {
                var resourceUserAccessService = context.RequestServices.GetRequiredService<IResourceUserAccessService>();
                isMember = await resourceUserAccessService.IsCurrentUserMemberOfSpaceAsync(currentSpaceId);
            }
            catch
            {
                isMember = false;
            }

            if (!isMember)
            {
                context.Response.StatusCode = StatusCodes.Status403Forbidden;
                context.Response.ContentType = "text/plain";
                await context.Response.WriteAsync("You do not have access to this space.");
                return;
            }
        }

        await _next(context);
    }
}
