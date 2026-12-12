# frozen_string_literal: true

require "minitest/autorun"
require_relative "../scripts/factory/workflow-invariants"
require_relative "../scripts/factory/models"

class WorkflowInvariantsTest < Minitest::Test
  SHA = "a" * 40
  BASE = <<~YAML
    on: [push]
    permissions: {}
    jobs:
      ci-core:
        runs-on: ubuntu-latest
        permissions:
          contents: read
        steps:
          - uses: actions/checkout@#{SHA}
      ci-ios:
        runs-on: macos-latest
        steps:
          - run: echo ok
  YAML

  def check(text, trusted = [])
    FactoryWorkflowInvariants.validate(".github/workflows/ci.yml", text, BASE, trusted)
  end

  def test_accepts_existing_minimal_workflow
    assert_empty check(BASE)
  end

  def test_rejects_missing_required_job
    refute_empty check(BASE.sub("ci-core:", "other:"))
    refute_empty FactoryWorkflowInvariants.validate(".github/workflows/ci-ios.yml", BASE.sub("ci-ios:", "other:"), BASE, [])
  end

  def test_required_job_with_dependencies_must_run_after_failed_or_skipped_jobs
    with_needs = BASE.sub("ci-core:", "ci-core:\n    needs: ci-ios")
    refute_empty check(with_needs)
    assert_empty check(with_needs.sub("needs: ci-ios", "needs: ci-ios\n    if: always()"))
  end

  def test_core_cannot_suppress_base_preflight_or_its_result
    path = ".github/workflows/ci.yml"
    base = File.read(File.join(__dir__, "..", path))
    [
      ["needs: ci-preflight", "needs: []"],
      ["if: ${{ always() }}", "if: 'false'"],
      ["name: Require preflight", "name: Require preflight\n        continue-on-error: true"],
      ['run: test "$PREFLIGHT_RESULT" = success', "run: echo ignored"],
      ["jobs:", "defaults:\n  run:\n    shell: 'true {0}'\njobs:"]
    ].each do |old, replacement|
      changed = base.sub(old, replacement)
      refute_equal base, changed
      refute_empty FactoryWorkflowInvariants.validate(path, changed, base, [])
    end
  end

  def test_ios_workflow_runs_on_pull_requests_and_main_pushes
    path = File.join(__dir__, "..", ".github", "workflows", "ci-ios.yml")
    workflow = FactoryWorkflowInvariants.parse(File.read(path))
    events = workflow.fetch("on", workflow[true])
    assert events.key?("pull_request")
    assert_equal ["main"], events.fetch("push").fetch("branches")
    assert_empty FactoryWorkflowInvariants.validate(".github/workflows/ci-ios.yml", File.read(path), nil, [])
    changed = File.read(path).sub("contents: read", "contents: write")
    refute_empty FactoryWorkflowInvariants.validate(".github/workflows/ci-ios.yml", changed, nil, [])
  end

  def test_rejects_write_escalation
    refute_empty check(BASE.sub("contents: read", "contents: write"))
  end

  def test_rejects_ambiguous_permissions_and_step_keys
    assert_raises(ArgumentError) { check(BASE.sub("permissions: {}", "permissions: write-all\npermissions: {}")) }
    assert_raises(ArgumentError) { check(BASE.sub("- uses:", "- UsEs:")) }
  end

  def test_rejects_unpinned_action
    refute_empty check(BASE.sub(SHA, "v4"))
  end

  def test_rejects_local_action_with_fake_sha
    refute_empty check(BASE.sub("actions/checkout@#{SHA}", "./.github/actions/check@#{SHA}"))
  end

  def test_allows_new_read_permission_without_guard_diffing
    changed = BASE.sub("contents: read", "contents: read\n      actions: read")
    assert_empty check(changed)
  end

  def test_rejects_checkout_for_pull_request_target
    refute_empty check(BASE.sub("[push]", "[pull_request_target]"))
  end

  def test_rejects_shell_fetch_for_pull_request_target
    changed = BASE.sub("[push]", "[pull_request_target]")
                  .sub("uses: actions/checkout@#{SHA}", "run: git fetch origin refs/pull/42/head")
    refute_empty check(changed)
  end

  def test_requires_verified_main_only_environment_for_secret
    changed = BASE.sub("[push]", "[schedule]").sub("runs-on: ubuntu-latest", "runs-on: ubuntu-latest\n    environment: factory\n    env:\n      TOKEN: ${{ secrets.TOKEN }}")
    refute_empty check(changed)
    assert_empty check(changed, ["factory"])
    refute_empty check(changed.sub("[schedule]", "[push]"), ["factory"])
  end

  def test_requires_trusted_environment_on_pull_request_target
    changed = BASE.sub("[push]", "[pull_request_target]")
                  .sub("runs-on: ubuntu-latest", "runs-on: ubuntu-latest\n    environment: factory\n    env:\n      TOKEN: ${{ secrets.TOKEN }}")
    refute_empty check(changed)
  end

  def test_repository_workflows_do_not_use_pull_request_target
    workflows = Dir.glob(File.join(__dir__, "..", ".github", "workflows", "*.yml"))
    refute_empty workflows
    workflows.each do |path|
      refute_match(/^\s*pull_request_target:/, File.read(path), path)
    end
  end

  def test_rejects_untrusted_workflow_run_checkout
    changed = BASE.sub("[push]", "[workflow_run]")
    refute_empty check(changed)
    assert_empty check(changed.sub("uses: actions/checkout@#{SHA}", "uses: actions/checkout@#{SHA}\n        with:\n          ref: main"))
    refute_empty check(changed.sub("uses: actions/checkout@#{SHA}", "uses: Actions/Checkout@#{SHA}\n        with:\n          repository: example/other\n          ref: main"))
  end

  def test_event_sha_checkout_requires_exclusive_workflow_run_trigger
    change = BASE.sub("uses: actions/checkout@#{SHA}", "uses: actions/checkout@#{SHA}\n        with:\n          ref: ${{ github.sha }}")
    ["workflow_run", "[workflow_run]", "{workflow_run: {workflows: [CI]}}"].each do |events|
      assert_empty check(change.sub("[push]", events))
    end
    refute_empty check(change.sub("[push]", "[workflow_run, pull_request]"))
    refute_empty check(change.sub("[push]", "{workflow_run: {}, pull_request: {}}"))
  end

  def test_rejects_inherited_secrets
    refute_empty check(BASE.sub("ci-ios:\n", "ci-ios:\n    secrets: inherit\n"))
  end

  def test_flags_control_plane_paths
    assert FactoryWorkflowInvariants.control_plane?(["scripts/repo-settings/apply.sh"])
    assert FactoryWorkflowInvariants.control_plane?(["scripts/nested/example.py"])
    assert FactoryWorkflowInvariants.control_plane?(["scripts/factory/workflow-invariants.rb"])
    assert FactoryWorkflowInvariants.control_plane?([".github/workflows/ci.yml"])
    assert FactoryWorkflowInvariants.control_plane?([".github/rulesets/main.json"])
    assert FactoryWorkflowInvariants.control_plane?(["config/factory/settings.yml"])
    assert FactoryWorkflowInvariants.control_plane?(["tests/test_register_merge_app.py"])
    assert FactoryWorkflowInvariants.control_plane?(["tests/workflow_invariants_test.rb"])
    assert FactoryWorkflowInvariants.control_plane?([".gitleaks.toml"])
    assert FactoryWorkflowInvariants.control_plane?(["scripts/install-ci-tools.sh"])
    assert FactoryWorkflowInvariants.control_plane?(["tests/test_ci_concurrency.py"])
    assert FactoryWorkflowInvariants.control_plane?(["tests/test_assignment_isolation.py"])
    refute FactoryWorkflowInvariants.control_plane?(["Packages/Core/Sources/Core/CareEvent.swift"])
    refute FactoryWorkflowInvariants.control_plane?(["App/FactoryView.swift"])
    assert FactoryWorkflowInvariants.control_plane?(["tests/test_command_acks.py"])
    assert FactoryWorkflowInvariants.control_plane?(["tests/test_watchdog.py"])
  end

  def test_repository_model_policy
    root = File.expand_path("..", __dir__)
    config = FactoryModels.load(File.join(root, ".github/factory/models.yml"))
    workflows = Dir.glob(File.join(root, ".github/workflows/*.md"))
    refute_empty workflows
    workflows.each do |path|
      FactoryModels.validate_workflow(config, File.basename(path), File.read(path))
    end
    Dir.glob(File.join(root, ".github/agents/*.agent.md")).each do |path|
      FactoryModels.validate_agent(config, File.read(path))
    end
  end

  def test_rejects_unpinned_or_unapproved_model_knobs
    root = File.expand_path("..", __dir__)
    config = FactoryModels.load(File.join(root, ".github/factory/models.yml"))
    workflow = File.read(File.join(root, ".github/workflows/factory-planner.md"))
    assert_raises(ArgumentError) do
      FactoryModels.validate_workflow(config, "factory-planner.md", workflow.sub("model: gpt-6.2-astra", "model: auto"))
    end
    assert_raises(ArgumentError) do
      FactoryModels.validate_workflow(config, "factory-planner.md", workflow.sub("    model: gpt-6.2-astra\n", ""))
    end
    assert_raises(ArgumentError) { FactoryModels.validate_agent(config, "---\nname: test\n---\n") }
    assert_raises(ArgumentError) { FactoryModels.validate_agent(config, "---\nmodel: claude-haiku-5.5\n---\n") }
  end

  def test_compiled_planner_and_detector_use_policy_without_fallback
    root = File.expand_path("..", __dir__)
    config = FactoryModels.load(File.join(root, ".github/factory/models.yml"))
    lock = YAML.safe_load_file(File.join(root, ".github/workflows/factory-planner.lock.yml"))
    { "agent" => "planner", "detection" => "threat_detection" }.each do |job, role|
      environments = lock.fetch("jobs").fetch(job).fetch("steps").filter_map { |step| step["env"] }
      model_envs = environments.select { |env| env.key?("COPILOT_MODEL") }
      assert_equal 1, model_envs.length
      assert_equal FactoryModels.for_role(config, role, "gh_aw"), model_envs.first.fetch("COPILOT_MODEL")
      refute model_envs.first.key?("GH_AW_MODEL_FALLBACK")
    end
  end
end
