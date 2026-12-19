using System.Linq.Expressions;
using System.Reflection;
using System.Security.Claims;
using AspNetToolkit.Enums;
using AspNetToolkit.Services;
using Microsoft.AspNetCore.Http;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata;
using Microsoft.EntityFrameworkCore.Query;
using Microsoft.Extensions.Logging.Abstractions;
using WorkspaceAPIs.Data;
using WorkspaceAPIs.DTOs;
using WorkspaceAPIs.Entities;
using WorkspaceAPIs.Enums;
using WorkspaceAPIs.Features.TenantModelProvider.Helpers;
using WorkspaceAPIs.Repos;
using WorkspaceAPIs.Services;

using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.VoiceSettings;

/// <summary>
/// Validates the tenant voice settings service authorization helpers, provider mapping,
/// credential resolution and concurrent first-save behavior.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class TenantVoiceSettingsHarness
{
    /// <summary>Runs the tenant voice settings cases and returns the failure count.</summary>
    public static int Run()
    {
        var failures = 0;

        failures += RunCase("VoiceSettingsMapsMultiwordProviderTokens", () =>
        {
            RunProviderMappingCase().GetAwaiter().GetResult();
        });

        failures += RunCase("VoiceSettingsRejectsSignedNumericCapabilities", () =>
        {
            foreach (var raw in new[] { "1", "+1", "-1", "  +1  ", "999", "-5", "+", "-" })
                AssertTrue(
                    EnabledModelHelpers.ParseCapability(raw) is null,
                    $"Capability '{raw}' should be rejected.");

            AssertEqual(ModelCapabilityEnum.Stt, EnabledModelHelpers.ParseCapability("stt"));
            AssertEqual(ModelCapabilityEnum.ImageGeneration, EnabledModelHelpers.ParseCapability("image-generation"));
        });

        failures += RunCase("VoiceSettingsReadUsesProviderCurrentCredential", () =>
        {
            RunCredentialRotationCase().GetAwaiter().GetResult();
        });

        failures += RunCase("VoiceSettingsConcurrentFirstSaveSerializes", () =>
        {
            RunConcurrentFirstSaveCase().GetAwaiter().GetResult();
        });

        failures += RunCase("VoiceSettingsStaleChoicePreservedOnOtherSectionEdit", () =>
        {
            RunStaleChoicePreservationCase().GetAwaiter().GetResult();
        });

        failures += RunCase("VoiceSettingsFirstSavePersistsDisabledFlags", () =>
        {
            RunFirstSaveDisabledFlagsCase().GetAwaiter().GetResult();
        });

        return failures;
    }

    private static async Task RunProviderMappingCase()
    {
        var mappings = new (LLMProviderTypesEnum Provider, string Expected)[]
        {
            (LLMProviderTypesEnum.OpenAI, "openai"),
            (LLMProviderTypesEnum.Anthropic, "anthropic"),
            (LLMProviderTypesEnum.ElevenLabs, "elevenlabs"),
            (LLMProviderTypesEnum.Ollama, "ollama"),
            (LLMProviderTypesEnum.OpenRouter, "openrouter"),
            (LLMProviderTypesEnum.Groq, "groq"),
            (LLMProviderTypesEnum.Bedrock, "bedrock"),
            (LLMProviderTypesEnum.Mistral, "mistral"),
            (LLMProviderTypesEnum.AzureAi, "azure_ai"),
            (LLMProviderTypesEnum.AwsPolly, "aws_polly"),
            (LLMProviderTypesEnum.VertexAi, "vertex_ai"),
            (LLMProviderTypesEnum.A2aAgent, "a2a_agent"),
            (LLMProviderTypesEnum.AmazonNova, "amazon_nova"),
            (LLMProviderTypesEnum.NanoGpt, "nano-gpt"),
            (LLMProviderTypesEnum.OllamaCloud, "ollamacloud"),
            (LLMProviderTypesEnum.TextCompletionCodestral, "text-completion-codestral"),
            (LLMProviderTypesEnum.Gemini, "googlegemini"),
        };

        var tenantId = Guid.NewGuid();
        foreach (var (providerType, expected) in mappings)
        {
            var credentialId = Guid.NewGuid();
            var provider = new TenantModelProvider
            {
                Id = Guid.NewGuid(),
                TenantId = tenantId,
                ProviderType = providerType,
                CredentialId = credentialId,
                EnabledModels = new List<EnabledModel>
                {
                    new() { ModelId = "test-model", Capability = "Stt" },
                },
            };
            var saved = new TenantVoiceSettings
            {
                TenantId = tenantId,
                DictationEnabled = true,
                DictationProviderType = providerType,
                DictationModelId = "test-model",
                DictationCredentialId = credentialId,
            };
            var service = CreateService(
                tenantId,
                new[] { provider },
                new Dictionary<Guid, (string Name, bool IsTenantScope)>
                {
                    [credentialId] = ("test-credential", true),
                },
                saved);

            var response = await service.GetVoiceSettingsAsync();
            AssertEqual(200, response.StatusCode);
            AssertEqual(expected, response.Data!.Dictation.Provider);
            AssertEqual(providerType, response.Data.Dictation.ProviderType);
            AssertEqual("test-model", response.Data.Dictation.ModelId);
            AssertEqual("test-credential", response.Data.Dictation.CredentialName);
            AssertEqual(true, response.Data.Dictation.SavedChoiceInEffect);

            AssertTrue(
                EnabledModelHelpers.IsModelCallAuthorized(provider, expected, "test-model", "stt"),
                $"{providerType} should authorize pipeline provider '{expected}'.");
            AssertTrue(
                EnabledModelHelpers.IsModelCallAuthorized(provider, providerType.ToString(), "test-model", "stt"),
                $"{providerType} should authorize its enum name.");
            var mismatchedProvider = expected == "openai" ? "anthropic" : "openai";
            AssertTrue(
                !EnabledModelHelpers.IsModelCallAuthorized(provider, mismatchedProvider, "test-model", "stt"),
                $"{providerType} should not authorize {mismatchedProvider}.");
        }
    }

    private static async Task RunCredentialRotationCase()
    {
        var tenantId = Guid.NewGuid();
        var oldCredentialId = Guid.NewGuid();
        var currentCredentialId = Guid.NewGuid();
        var provider = new TenantModelProvider
        {
            Id = Guid.NewGuid(),
            TenantId = tenantId,
            ProviderType = LLMProviderTypesEnum.OpenAI,
            CredentialId = currentCredentialId,
            EnabledModels = new List<EnabledModel>
            {
                new() { ModelId = "gpt-4o-mini-transcribe", Capability = "Stt" },
                new() { ModelId = "gpt-4o-mini-tts", Capability = "Tts" },
            },
        };
        var saved = new TenantVoiceSettings
        {
            TenantId = tenantId,
            DictationEnabled = true,
            DictationProviderType = LLMProviderTypesEnum.OpenAI,
            DictationModelId = "gpt-4o-mini-transcribe",
            DictationCredentialId = oldCredentialId,
            ReadAloudEnabled = true,
            ReadAloudProviderType = LLMProviderTypesEnum.OpenAI,
            ReadAloudModelId = "gpt-4o-mini-tts",
            ReadAloudCredentialId = oldCredentialId,
            ReadAloudVoiceId = "alloy",
        };
        var service = CreateService(
            tenantId,
            new[] { provider },
            new Dictionary<Guid, (string Name, bool IsTenantScope)>
            {
                [currentCredentialId] = ("rotated-key", true),
            },
            saved);

        var response = await service.GetVoiceSettingsAsync();
        AssertEqual(200, response.StatusCode);
        AssertEqual("rotated-key", response.Data!.Dictation.CredentialName);
        AssertEqual("rotated-key", response.Data.ReadAloud.CredentialName);
        AssertEqual(true, response.Data.Dictation.SavedChoiceInEffect);
        AssertEqual(true, response.Data.ReadAloud.SavedChoiceInEffect);
        AssertEqual("alloy", response.Data.ReadAloud.VoiceId);
    }

    private static async Task RunConcurrentFirstSaveCase()
    {
        var tenantId = Guid.NewGuid();
        var userId = Guid.NewGuid();
        var credentialId = Guid.NewGuid();
        var provider = new TenantModelProvider
        {
            Id = Guid.NewGuid(),
            TenantId = tenantId,
            ProviderType = LLMProviderTypesEnum.OpenAI,
            CredentialId = credentialId,
            EnabledModels = new List<EnabledModel>
            {
                new() { ModelId = "gpt-4o-mini-transcribe", Capability = "Stt" },
                new() { ModelId = "gpt-4o-mini-tts", Capability = "Tts" },
            },
        };
        var credentialNames = new Dictionary<Guid, (string Name, bool IsTenantScope)>
        {
            [credentialId] = ("concurrent-key", true),
        };

        TenantVoiceSettings? stored = null;
        var inserts = 0;
        var updates = 0;
        var advisoryLocks = 0;
        using var transactionGate = new SemaphoreSlim(1, 1);

        var tenantProviderRepo = CreateProxy<ITenantModelProviderRepo>((method, _) => method.Name switch
        {
            "GetByConditionAsync" => new TestAsyncEnumerable<TenantModelProvider>(new[] { provider }),
            _ => throw new NotSupportedException(method.Name),
        });
        var vaultCredentialRepo = CreateProxy<IVaultCredentialRepo>((method, _) => method.Name switch
        {
            "GetProviderCredentialNamesAsync" => Task.FromResult(
                new Dictionary<Guid, (string Name, bool IsTenantScope)>(credentialNames)),
            _ => throw new NotSupportedException(method.Name),
        });
        var tenantVoiceSettingsRepo = CreateProxy<ITenantVoiceSettingsRepo>((method, args) => method.Name switch
        {
            "GetByConditionAsync" => stored is null
                ? new TestAsyncEnumerable<TenantVoiceSettings>(Array.Empty<TenantVoiceSettings>())
                : new TestAsyncEnumerable<TenantVoiceSettings>(new[] { stored }),
            "InsertAsync" => InsertAsync((TenantVoiceSettings)args![0]!),
            "Update" => UpdateSettings((TenantVoiceSettings)args![0]!),
            _ => throw new NotSupportedException(method.Name),
        });
        Task InsertAsync(TenantVoiceSettings entity)
        {
            if (stored is not null)
                throw new InvalidOperationException("Duplicate tenant voice settings row.");
            stored = entity;
            inserts++;
            return Task.CompletedTask;
        }

        object? UpdateSettings(TenantVoiceSettings entity)
        {
            stored = entity;
            updates++;
            return null;
        }

        async Task RunSerializedTransaction(Func<Task> operation)
        {
            await transactionGate.WaitAsync();
            try
            {
                await operation();
            }
            finally
            {
                transactionGate.Release();
            }
        }

        // Track advisory locks through the proxy; serialization happens in the transaction wrapper.
        // IMPORTANT NOTE: without the transaction lock both callers read a missing row and insert,
        // which reproduces the unique TenantId index failure.
        var unitOfWork = CreateProxy<IUnitOfWork>((method, args) => method.Name switch
        {
            "get_TenantModelProviderRepo" => tenantProviderRepo,
            "get_VaultCredentialRepo" => vaultCredentialRepo,
            "get_TenantVoiceSettingsRepo" => tenantVoiceSettingsRepo,
            "SaveAsync" => Task.FromResult(true),
            "ExecuteInTransactionAsync" => RunSerializedTransaction((Func<Task>)args![0]!),
            "AcquireAdvisoryLockAsync" => AcquireLock(),
            _ => throw new NotSupportedException(method.Name),
        });
        Task AcquireLock()
        {
            Interlocked.Increment(ref advisoryLocks);
            return Task.CompletedTask;
        }

        var update = new TenantVoiceSettingsUpdateDto
        {
            Dictation = new TenantDictationSettingsUpdateDto
            {
                Enabled = true,
                UsesPlatformCredits = false,
                ProviderType = LLMProviderTypesEnum.OpenAI,
                ModelId = "gpt-4o-mini-transcribe",
            },
            ReadAloud = new TenantReadAloudSettingsUpdateDto
            {
                Enabled = true,
                ProviderType = LLMProviderTypesEnum.OpenAI,
                ModelId = "gpt-4o-mini-tts",
                VoiceId = "alloy",
            },
        };

        var service = CreateService(unitOfWork, tenantId, userId);
        var results = await Task.WhenAll(
            service.SaveVoiceSettingsAsync(update),
            service.SaveVoiceSettingsAsync(update));

        AssertEqual(200, results[0].StatusCode);
        AssertEqual(200, results[1].StatusCode);
        AssertEqual(1, inserts);
        AssertEqual(1, updates);
        AssertEqual(2, advisoryLocks);
        AssertTrue(stored is not null, "The saved settings row should exist.");
        AssertEqual(tenantId, stored!.TenantId);
        AssertEqual("alloy", stored.ReadAloudVoiceId);
    }

    private static async Task RunStaleChoicePreservationCase()
    {
        var tenantId = Guid.NewGuid();
        var userId = Guid.NewGuid();
        var oldCredentialId = Guid.NewGuid();
        var saved = new TenantVoiceSettings
        {
            Id = Guid.NewGuid(),
            TenantId = tenantId,
            DictationEnabled = true,
            DictationProviderType = LLMProviderTypesEnum.OpenAI,
            DictationModelId = "gpt-4o-mini-transcribe",
            DictationCredentialId = oldCredentialId,
            DictationUsesPlatformCredits = false,
            ReadAloudEnabled = true,
            ReadAloudProviderType = LLMProviderTypesEnum.OpenAI,
            ReadAloudModelId = "gpt-4o-mini-tts",
            ReadAloudCredentialId = oldCredentialId,
            ReadAloudVoiceId = "alloy",
            CreatedByUserId = userId,
            LastModifiedByUserId = userId,
        };
        var updates = 0;

        var tenantProviderRepo = CreateProxy<ITenantModelProviderRepo>((method, _) => method.Name switch
        {
            "GetByConditionAsync" => new TestAsyncEnumerable<TenantModelProvider>(Array.Empty<TenantModelProvider>()),
            _ => throw new NotSupportedException(method.Name),
        });
        var vaultCredentialRepo = CreateProxy<IVaultCredentialRepo>((method, _) => method.Name switch
        {
            "GetProviderCredentialNamesAsync" => Task.FromResult(
                new Dictionary<Guid, (string Name, bool IsTenantScope)>()),
            _ => throw new NotSupportedException(method.Name),
        });
        var tenantVoiceSettingsRepo = CreateProxy<ITenantVoiceSettingsRepo>((method, args) => method.Name switch
        {
            "GetByConditionAsync" => new TestAsyncEnumerable<TenantVoiceSettings>(new[] { saved }),
            "Update" => UpdateSaved((TenantVoiceSettings)args![0]!),
            _ => throw new NotSupportedException(method.Name),
        });
        object? UpdateSaved(TenantVoiceSettings entity)
        {
            saved = entity;
            updates++;
            return null;
        }

        var unitOfWork = CreateProxy<IUnitOfWork>((method, args) => method.Name switch
        {
            "get_TenantModelProviderRepo" => tenantProviderRepo,
            "get_VaultCredentialRepo" => vaultCredentialRepo,
            "get_TenantVoiceSettingsRepo" => tenantVoiceSettingsRepo,
            "SaveAsync" => Task.FromResult(true),
            "ExecuteInTransactionAsync" => ((Func<Task>)args![0]!)(),
            "AcquireAdvisoryLockAsync" => Task.CompletedTask,
            _ => throw new NotSupportedException(method.Name),
        });

        var service = CreateService(unitOfWork, tenantId, userId);
        var dictationStaleResponse = await service.SaveVoiceSettingsAsync(new TenantVoiceSettingsUpdateDto
        {
            Dictation = new TenantDictationSettingsUpdateDto
            {
                Enabled = true,
                UsesPlatformCredits = false,
                ProviderType = LLMProviderTypesEnum.OpenAI,
                ModelId = "gpt-4o-mini-transcribe",
            },
            ReadAloud = new TenantReadAloudSettingsUpdateDto
            {
                Enabled = false,
                ProviderType = null,
                ModelId = null,
                VoiceId = null,
            },
        });

        AssertEqual(200, dictationStaleResponse.StatusCode);
        AssertEqual(false, dictationStaleResponse.Data!.Dictation.SavedChoiceInEffect);
        AssertEqual(LLMProviderTypesEnum.OpenAI, dictationStaleResponse.Data.Dictation.SavedProviderType);
        AssertEqual("gpt-4o-mini-transcribe", dictationStaleResponse.Data.Dictation.SavedModelId);
        AssertEqual(false, dictationStaleResponse.Data.Dictation.SavedUsesPlatformCredits);
        AssertEqual(LLMProviderTypesEnum.OpenAI, saved.DictationProviderType);
        AssertEqual("gpt-4o-mini-transcribe", saved.DictationModelId);
        AssertEqual(false, saved.ReadAloudEnabled);
        AssertEqual<LLMProviderTypesEnum?>(null, saved.ReadAloudProviderType);
        AssertEqual<string?>(null, saved.ReadAloudModelId);
        AssertEqual<string?>(null, saved.ReadAloudVoiceId);
        AssertEqual(1, updates);

        saved.DictationEnabled = true;
        saved.DictationProviderType = LLMProviderTypesEnum.OpenAI;
        saved.DictationModelId = "gpt-4o-mini-transcribe";
        saved.DictationCredentialId = oldCredentialId;
        saved.DictationUsesPlatformCredits = false;
        saved.ReadAloudEnabled = true;
        saved.ReadAloudProviderType = LLMProviderTypesEnum.OpenAI;
        saved.ReadAloudModelId = "gpt-4o-mini-tts";
        saved.ReadAloudCredentialId = oldCredentialId;
        saved.ReadAloudVoiceId = "alloy";

        var readAloudStaleResponse = await service.SaveVoiceSettingsAsync(new TenantVoiceSettingsUpdateDto
        {
            Dictation = new TenantDictationSettingsUpdateDto
            {
                Enabled = true,
                UsesPlatformCredits = true,
            },
            ReadAloud = new TenantReadAloudSettingsUpdateDto
            {
                Enabled = true,
                ProviderType = LLMProviderTypesEnum.OpenAI,
                ModelId = "gpt-4o-mini-tts",
                VoiceId = "alloy",
            },
        });

        AssertEqual(200, readAloudStaleResponse.StatusCode);
        AssertEqual(true, readAloudStaleResponse.Data!.Dictation.UsesPlatformCredits);
        AssertEqual(true, saved.DictationUsesPlatformCredits);
        AssertEqual(false, readAloudStaleResponse.Data.ReadAloud.SavedChoiceInEffect);
        AssertEqual(LLMProviderTypesEnum.OpenAI, readAloudStaleResponse.Data.ReadAloud.SavedProviderType);
        AssertEqual("gpt-4o-mini-tts", readAloudStaleResponse.Data.ReadAloud.SavedModelId);
        AssertEqual("alloy", readAloudStaleResponse.Data.ReadAloud.SavedVoiceId);
        AssertEqual<LLMProviderTypesEnum?>(LLMProviderTypesEnum.OpenAI, saved.ReadAloudProviderType);
        AssertEqual("gpt-4o-mini-tts", saved.ReadAloudModelId);
        AssertEqual("alloy", saved.ReadAloudVoiceId);
        AssertEqual(2, updates);
    }

    private static async Task RunFirstSaveDisabledFlagsCase()
    {
        var modelOptions = new DbContextOptionsBuilder<WorkspaceDbContext>()
            .UseNpgsql(
                "Host=localhost;Database=unused;Username=unused;Password=unused",
                npgsqlOptions => npgsqlOptions.UseVector())
            .Options;
        using (var modelContext = new WorkspaceDbContext(new FakeTenantService(), modelOptions))
        {
            var entityType = modelContext.Model.FindEntityType(typeof(TenantVoiceSettings));
            AssertTrue(entityType is not null, "TenantVoiceSettings must be in the EF model.");
            foreach (var propertyName in new[]
                     {
                         nameof(TenantVoiceSettings.DictationEnabled),
                         nameof(TenantVoiceSettings.ReadAloudEnabled),
                     })
            {
                var property = entityType!.FindProperty(propertyName);
                AssertTrue(property is not null, $"{propertyName} must be a mapped property.");
                AssertEqual(
                    ValueGenerated.Never,
                    property!.ValueGenerated,
                    $"{propertyName} must not rely on a store default that turns false into true.");
            }
        }

        var connectionString = Environment.GetEnvironmentVariable("VOICE_SETTINGS_EF_TEST_CONNECTION");
        if (string.IsNullOrWhiteSpace(connectionString))
            return;

        var tenantId = Guid.NewGuid();
        var userId = Guid.NewGuid();
        var options = new DbContextOptionsBuilder<WorkspaceDbContext>()
            .UseNpgsql(connectionString, npgsqlOptions => npgsqlOptions.UseVector())
            .Options;
        var tenantService = new FakeTenantService
        {
            CurrentTenantId = tenantId,
            CurrentUserId = userId,
        };
        await using var context = new WorkspaceDbContext(tenantService, options);
        await using var transaction = await context.Database.BeginTransactionAsync();
        try
        {
            context.Users.Add(new WorkspaceUser
            {
                Id = userId,
                TenantId = tenantId,
                UserName = $"voice-settings-harness-{userId:N}",
                FirstName = "Voice",
                LastName = "Harness",
            });
            await context.SaveChangesAsync();

            context.TenantVoiceSettings.Add(new TenantVoiceSettings
            {
                Id = Guid.NewGuid(),
                TenantId = tenantId,
                DictationEnabled = false,
                ReadAloudEnabled = false,
                DictationUsesPlatformCredits = true,
                CreatedByUserId = userId,
                LastModifiedByUserId = userId,
                CreatedOn = DateTimeOffset.UtcNow,
                LastModifiedOn = DateTimeOffset.UtcNow,
            });
            await context.SaveChangesAsync();

            context.ChangeTracker.Clear();
            var reloaded = await context.TenantVoiceSettings
                .SingleAsync(settings => settings.TenantId == tenantId);
            AssertEqual(false, reloaded.DictationEnabled, "A first save must persist Dictation off.");
            AssertEqual(false, reloaded.ReadAloudEnabled, "A first save must persist Read aloud off.");
        }
        finally
        {
            await transaction.RollbackAsync();
        }
    }

    private static TenantVoiceSettingsService CreateService(
        Guid tenantId,
        IReadOnlyCollection<TenantModelProvider> providers,
        IReadOnlyDictionary<Guid, (string Name, bool IsTenantScope)> credentialNames,
        TenantVoiceSettings? saved)
    {
        var tenantProviderRepo = CreateProxy<ITenantModelProviderRepo>((method, _) => method.Name switch
        {
            "GetByConditionAsync" => new TestAsyncEnumerable<TenantModelProvider>(providers),
            _ => throw new NotSupportedException(method.Name),
        });
        var vaultCredentialRepo = CreateProxy<IVaultCredentialRepo>((method, _) => method.Name switch
        {
            "GetProviderCredentialNamesAsync" => Task.FromResult(
                new Dictionary<Guid, (string Name, bool IsTenantScope)>(credentialNames)),
            _ => throw new NotSupportedException(method.Name),
        });
        var tenantVoiceSettingsRepo = CreateProxy<ITenantVoiceSettingsRepo>((method, _) => method.Name switch
        {
            "GetByConditionAsync" => saved is null
                ? new TestAsyncEnumerable<TenantVoiceSettings>(Array.Empty<TenantVoiceSettings>())
                : new TestAsyncEnumerable<TenantVoiceSettings>(new[] { saved }),
            _ => throw new NotSupportedException(method.Name),
        });
        var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
        {
            "get_TenantModelProviderRepo" => tenantProviderRepo,
            "get_VaultCredentialRepo" => vaultCredentialRepo,
            "get_TenantVoiceSettingsRepo" => tenantVoiceSettingsRepo,
            _ => throw new NotSupportedException(method.Name),
        });
        return CreateService(unitOfWork, tenantId, Guid.NewGuid());
    }

    private static TenantVoiceSettingsService CreateService(
        IUnitOfWork unitOfWork,
        Guid tenantId,
        Guid userId)
    {
        var identity = new ClaimsIdentity(new[]
        {
            new Claim("uid", userId.ToString()),
            new Claim("tntid", tenantId.ToString()),
        }, "Test");
        var httpContext = new DefaultHttpContext { User = new ClaimsPrincipal(identity) };
        var httpContextAccessor = new HttpContextAccessor { HttpContext = httpContext };
        var tenantService = new FakeTenantService { CurrentTenantId = tenantId, CurrentUserId = userId };
        return new TenantVoiceSettingsService(
            NullLogger<TenantVoiceSettingsService>.Instance,
            unitOfWork,
            httpContextAccessor,
            tenantService);
    }

    private static T CreateProxy<T>(Func<MethodInfo, object?[]?, object?> handler) where T : class
    {
        var proxy = DispatchProxy.Create<T, TestDispatchProxy>();
        ((TestDispatchProxy)(object)proxy).Handler = handler;
        return proxy;
    }

    public class TestDispatchProxy : DispatchProxy
    {
        public Func<MethodInfo, object?[]?, object?> Handler { get; set; } = null!;

        protected override object? Invoke(MethodInfo? targetMethod, object?[]? args) =>
            Handler(targetMethod!, args);
    }

    private sealed class FakeTenantService : ICurrentTenantService
    {
        public Guid CurrentTenantId { get; set; }
        public Guid CurrentUserId { get; set; }
        public Guid CurrentSpaceId { get; set; }
        public ConfigureEnvironmentType CurrentEnvType { get; set; } = ConfigureEnvironmentType.Dev;
        public string CurrentTenantContainerName => "test";
        public Task<string> SetTenantAndUser(string tenantId, string userId) => Task.FromResult("pass");
    }

    private sealed class TestAsyncQueryProvider<TEntity>(IQueryProvider inner) : IAsyncQueryProvider
    {
        public IQueryable CreateQuery(Expression expression) => new TestAsyncEnumerable<TEntity>(expression);
        public IQueryable<TElement> CreateQuery<TElement>(Expression expression) =>
            new TestAsyncEnumerable<TElement>(expression);
        public object? Execute(Expression expression) => inner.Execute(expression);
        public TResult Execute<TResult>(Expression expression) => inner.Execute<TResult>(expression);

        public TResult ExecuteAsync<TResult>(Expression expression, CancellationToken cancellationToken)
        {
            var resultType = typeof(TResult).GetGenericArguments()[0];
            var result = typeof(IQueryProvider)
                .GetMethod(nameof(IQueryProvider.Execute), 1, new[] { typeof(Expression) })!
                .MakeGenericMethod(resultType)
                .Invoke(inner, new object[] { expression });
            return (TResult)typeof(Task)
                .GetMethod(nameof(Task.FromResult))!
                .MakeGenericMethod(resultType)
                .Invoke(null, new object?[] { result })!;
        }
    }

    private sealed class TestAsyncEnumerable<T> : EnumerableQuery<T>, IAsyncEnumerable<T>, IQueryable<T>
    {
        public TestAsyncEnumerable(IEnumerable<T> enumerable) : base(enumerable)
        {
        }

        public TestAsyncEnumerable(Expression expression) : base(expression)
        {
        }

        public IAsyncEnumerator<T> GetAsyncEnumerator(CancellationToken cancellationToken = default) =>
            new TestAsyncEnumerator<T>(this.AsEnumerable().GetEnumerator());

        IQueryProvider IQueryable.Provider => new TestAsyncQueryProvider<T>(this);
    }

    private sealed class TestAsyncEnumerator<T>(IEnumerator<T> inner) : IAsyncEnumerator<T>
    {
        public T Current => inner.Current;

        public ValueTask<bool> MoveNextAsync() => new(inner.MoveNext());

        public ValueTask DisposeAsync()
        {
            inner.Dispose();
            return ValueTask.CompletedTask;
        }
    }
}
