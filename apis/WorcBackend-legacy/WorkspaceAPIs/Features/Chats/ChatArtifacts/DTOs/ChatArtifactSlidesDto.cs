namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Describes the slide pictures prepared for a PowerPoint chat artifact.
/// </summary>
public class ChatArtifactSlidesDto
{
    /// <summary>
    /// Gets or sets the number of slides, each available as a picture.
    /// </summary>
    public int SlideCount { get; set; }
}
