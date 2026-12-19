namespace NodeLibrary.TextNodes.Enums;

/// <summary>Base64 alphabet variants accepted or produced by the Base64 text nodes.</summary>
public enum Base64VariantEnum
{
    [Display(Name = "Standard", Description = "Standard Base64 alphabet (A-Z, a-z, 0-9, '+' and '/') with '=' padding.")]
    Standard = 0,

    [Display(Name = "URL-safe", Description = "URL-safe Base64 alphabet ('-' and '_' in place of '+' and '/'), without '=' padding.")]
    UrlSafe = 1,

    [Display(Name = "Auto", Description = "Decode-only: accepts both alphabets; on encode behaves as Standard.")]
    Auto = 2,

    [Display(Name = "Data URL", Description = "Data URL ('data:<mime-type>;base64,<data>'). Encode uses the MIME Type input and standard Base64 with '=' padding; decode accepts a Data URL or raw Base64.")]
    DataUrl = 3
}
