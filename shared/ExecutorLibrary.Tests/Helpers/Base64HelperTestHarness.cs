using System.Text;
using NodeLibrary.TextNodes.Enums;
using NodeLibrary.TextNodes.Helpers;
using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.Helpers;

public static class Base64HelperTestHarness
{
    public static int Run()
    {
        var failures = 0;
        failures += TestHarness.RunCase("DataUrlEncodeUsesMimeTypeAndStandardPayload", DataUrlEncodeUsesMimeTypeAndStandardPayload);
        failures += TestHarness.RunCase("DataUrlEncodeDefaultsMimeTypeAndKeepsPadding", DataUrlEncodeDefaultsMimeTypeAndKeepsPadding);
        failures += TestHarness.RunCase("DataUrlDecodeRoundTripsDataUrl", DataUrlDecodeRoundTripsDataUrl);
        failures += TestHarness.RunCase("DataUrlDecodeAcceptsBareBase64", DataUrlDecodeAcceptsBareBase64);
        failures += TestHarness.RunCase("DataUrlDecodeRejectsMissingBase64Marker", DataUrlDecodeRejectsMissingBase64Marker);
        failures += TestHarness.RunCase("ExistingBase64VariantsUnchanged", ExistingBase64VariantsUnchanged);
        return failures;
    }

    private static void DataUrlEncodeUsesMimeTypeAndStandardPayload()
    {
        var bytes = Encoding.UTF8.GetBytes("hello");
        AssertEqual(
            "data:text/plain;base64,aGVsbG8=",
            Base64Helper.Encode(bytes, Base64VariantEnum.DataUrl, "text/plain"));
    }

    private static void DataUrlEncodeDefaultsMimeTypeAndKeepsPadding()
    {
        var bytes = new byte[] { 0xfb, 0xef, 0xbe };
        AssertEqual(
            "data:application/octet-stream;base64,++++",
            Base64Helper.Encode(bytes, Base64VariantEnum.DataUrl));
    }

    private static void DataUrlDecodeRoundTripsDataUrl()
    {
        var payload = Encoding.UTF8.GetString(Base64Helper.Decode("data:text/plain;base64,aGVsbG8=", Base64VariantEnum.DataUrl));
        AssertEqual("hello", payload);

        var withParameters = Encoding.UTF8.GetString(Base64Helper.Decode("data:text/plain;charset=utf-8;base64,aGVsbG8=", Base64VariantEnum.DataUrl));
        AssertEqual("hello", withParameters);
    }

    private static void DataUrlDecodeAcceptsBareBase64()
    {
        var payload = Encoding.UTF8.GetString(Base64Helper.Decode("aGVs bG8=", Base64VariantEnum.DataUrl));
        AssertEqual("hello", payload);
    }

    private static void DataUrlDecodeRejectsMissingBase64Marker()
    {
        var markerError = false;
        try
        {
            Base64Helper.Decode("data:text/plain,SGVsbG8=", Base64VariantEnum.DataUrl);
        }
        catch (FormatException ex)
        {
            markerError = ex.Message.Contains(";base64", StringComparison.OrdinalIgnoreCase);
        }
        AssertTrue(markerError, "A Data URL without a ;base64 marker must throw a FormatException mentioning ;base64.");

        var commaError = false;
        try
        {
            Base64Helper.Decode("data:text/plain;base64", Base64VariantEnum.DataUrl);
        }
        catch (FormatException ex)
        {
            commaError = ex.Message.Contains(";base64", StringComparison.OrdinalIgnoreCase);
        }
        AssertTrue(commaError, "A data: value without a comma must throw a FormatException mentioning ;base64.");
    }

    private static void ExistingBase64VariantsUnchanged()
    {
        var hello = Encoding.UTF8.GetBytes("hello");
        AssertEqual("aGVsbG8=", Base64Helper.Encode(hello, Base64VariantEnum.Standard));
        AssertEqual("aGVsbG8", Base64Helper.Encode(hello, Base64VariantEnum.UrlSafe));
        AssertEqual("aGVsbG8=", Base64Helper.Encode(hello, Base64VariantEnum.Auto));

        AssertEqual("hello", Encoding.UTF8.GetString(Base64Helper.Decode("aGVsbG8=", Base64VariantEnum.Standard)));
        AssertEqual("hello", Encoding.UTF8.GetString(Base64Helper.Decode("aGVsbG8", Base64VariantEnum.UrlSafe)));
        AssertEqual("hello", Encoding.UTF8.GetString(Base64Helper.Decode("aGVsbG8", Base64VariantEnum.Auto)));
    }
}
