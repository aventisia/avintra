namespace NodeLibrary.Attributes;

/// <summary>
/// Passes the input to the node exactly as saved, without resolving <c>{{...}}</c> placeholders.
/// </summary>
[AttributeUsage(AttributeTargets.Property)]
public class KeepTemplateTextAttribute : Attribute { }
