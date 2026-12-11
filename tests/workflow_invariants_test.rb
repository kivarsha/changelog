# frozen_string_literal: true

require "minitest/autorun"
require_relative "../scripts/factory/workflow-invariants"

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
    refute_empty check(BASE.sub("ci-ios:", "other:"))
  end

  def test_rejects_write_escalation
    refute_empty check(BASE.sub("contents: read", "contents: write"))
  end

  def test_rejects_unpinned_action
    refute_empty check(BASE.sub(SHA, "v4"))
  end

  def test_rejects_local_action_with_fake_sha
    refute_empty check(BASE.sub("actions/checkout@#{SHA}", "./.github/actions/check@#{SHA}"))
  end

  def test_rejects_new_read_permission
    changed = BASE.sub("contents: read", "contents: read\n      actions: read")
    refute_empty check(changed)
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
    changed = BASE.sub("runs-on: ubuntu-latest", "runs-on: ubuntu-latest\n    environment: factory\n    env:\n      TOKEN: ${{ secrets.TOKEN }}")
    refute_empty check(changed)
    assert_empty check(changed, ["factory"])
  end

  def test_rejects_secret_on_pull_request_target_even_in_trusted_environment
    changed = BASE.sub("[push]", "[pull_request_target]")
                  .sub("runs-on: ubuntu-latest", "runs-on: ubuntu-latest\n    environment: factory\n    env:\n      TOKEN: ${{ secrets.TOKEN }}")
    assert check(changed, ["factory"]).any? { |error| error.include?("secrets are forbidden") }
  end

  def test_rejects_inherited_secrets
    refute_empty check(BASE.sub("ci-ios:\n", "ci-ios:\n    secrets: inherit\n"))
  end

  def test_flags_control_plane_paths
    assert FactoryWorkflowInvariants.owner_tap?(["scripts/repo-settings/apply.sh"])
    assert FactoryWorkflowInvariants.owner_tap?(["scripts/factory/workflow-invariants.rb"])
    assert FactoryWorkflowInvariants.owner_tap?([".github/workflows/ci.yml"])
    assert FactoryWorkflowInvariants.owner_tap?([".github/rulesets/main.json"])
    assert FactoryWorkflowInvariants.owner_tap?(["config/factory/settings.yml"])
    assert FactoryWorkflowInvariants.owner_tap?(["tests/test_register_merge_app.py"])
    assert FactoryWorkflowInvariants.owner_tap?(["tests/test_auto_merge_scope.py"])
    assert FactoryWorkflowInvariants.owner_tap?(["tests/workflow_invariants_test.rb"])
    assert FactoryWorkflowInvariants.owner_tap?([".gitleaks.toml"])
    assert FactoryWorkflowInvariants.owner_tap?(["scripts/install-ci-tools.sh"])
    refute FactoryWorkflowInvariants.owner_tap?(["Packages/Core/Sources/Core/CareEvent.swift"])
    refute FactoryWorkflowInvariants.owner_tap?(["App/FactoryView.swift"])
  end
end
