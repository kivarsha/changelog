#!/usr/bin/env ruby
# frozen_string_literal: true

require "json"
require "open3"
require "yaml"

module FactoryWorkflowInvariants
  CONTROL_PLANE = %r{\A(?:CODEOWNERS\z|\.gitleaks[^/]*\z|\.swiftlint[^/]*\z|(?:[^/]+/)*factory\.(?:json|ya?ml)\z|config/factory/|scripts/(?:factory/|repo-settings/|install-ci-tools\.sh\z)|\.github/(?:factory[^/]*|workflows/|rulesets/|actionlint\.yaml\z|github-app\.yml\z|CODEOWNERS\z)|tests/(?:workflow_invariants_test\.rb|test_(?:auto_merge_scope|diff_inventory|grant|planner|privacy|register_merge_app|repo_settings)\.py)\z)}i.freeze
  REQUIRED_JOBS = { ".github/workflows/ci.yml" => %w[ci-core ci-ios] }.freeze
  LEVELS = { "none" => 0, "read" => 1, "write" => 2 }.freeze

  def self.owner_tap?(paths)
    paths.any? { |path| CONTROL_PLANE.match?(path) }
  end

  def self.parse(text)
    value = YAML.safe_load(text, aliases: false)
    raise ArgumentError, "workflow must be a mapping" unless value.is_a?(Hash)

    value
  end

  def self.permissions(value)
    raise ArgumentError, "permissions must be an explicit mapping" unless value.is_a?(Hash)

    value.each_with_object({}) do |(key, level), result|
      raise ArgumentError, "invalid permission" unless key.is_a?(String) && LEVELS.key?(level)

      result[key] = LEVELS.fetch(level)
    end
  end

  def self.secret_reference?(value)
    case value
    when String
      value.scan(/\$\{\{(.*?)\}\}/m).any? { |expression| expression.first.match?(/\bsecrets\b/i) }
    when Hash
      value.any? { |key, entry| secret_reference?(key) || secret_reference?(entry) }
    when Array
      value.any? { |entry| secret_reference?(entry) }
    else
      false
    end
  end

  def self.target_event?(workflow)
    events = workflow.fetch("on", workflow[true])
    case events
    when String then events == "pull_request_target"
    when Array then events.include?("pull_request_target")
    when Hash then events.key?("pull_request_target")
    else false
    end
  end

  def self.validate(path, text, base_text, trusted_environments)
    workflow = parse(text)
    base = base_text ? parse(base_text) : {}
    errors = []
    root_permissions = permissions(workflow["permissions"])
    base_permissions = base["permissions"].is_a?(Hash) ? permissions(base["permissions"]) : {}
    root_permissions.each do |name, level|
      errors << "#{path}: top-level permission widened" if level > base_permissions.fetch(name, 0)
    end

    jobs = workflow["jobs"]
    raise ArgumentError, "jobs must be a mapping" unless jobs.is_a?(Hash)

    REQUIRED_JOBS.fetch(path, []).each do |name|
      errors << "#{path}: required job missing" unless jobs.key?(name)
    end
    errors << "#{path}: top-level secret reference" if secret_reference?(workflow.reject { |key, _| key == "jobs" })
    base_jobs = base["jobs"].is_a?(Hash) ? base["jobs"] : {}
    jobs.each do |name, job|
      raise ArgumentError, "job must be a mapping" unless job.is_a?(Hash)

      effective = job.key?("permissions") ? permissions(job["permissions"]) : root_permissions
      old_job = base_jobs[name].is_a?(Hash) ? base_jobs[name] : {}
      old_effective = old_job["permissions"].is_a?(Hash) ? permissions(old_job["permissions"]) : base_permissions
      effective.each do |permission, level|
        errors << "#{path}: job permission widened" if level > old_effective.fetch(permission, 0)
      end
      errors << "#{path}: inherited reusable-workflow secrets are forbidden" if job["secrets"] == "inherit"
      environment = job["environment"]
      environment = environment["name"] if environment.is_a?(Hash)
      if secret_reference?(job) && !trusted_environments.include?(environment)
        errors << "#{path}: secret reference outside a verified main-only environment"
      end
      if secret_reference?(job) && target_event?(workflow)
        errors << "#{path}: secrets are forbidden on pull_request_target"
      end
      steps = job["steps"] || []
      raise ArgumentError, "steps must be a sequence" unless steps.is_a?(Array)

      uses = [job["uses"]] + steps.filter_map { |step| step.is_a?(Hash) ? step["uses"] : nil }
      uses.compact.each do |action|
        unless action.is_a?(String) && !action.start_with?(".", "docker://") &&
            action.match?(/\A[^@\s]+@[0-9a-f]{40}(?:[0-9a-f]{24})?\z/)
          errors << "#{path}: action is not pinned to a full commit SHA"
        end
        if target_event?(workflow) && action.is_a?(String) && action.start_with?("actions/checkout@")
          errors << "#{path}: checkout is forbidden on pull_request_target"
        end
      end
      if target_event?(workflow)
        steps.each do |step|
          next unless step.is_a?(Hash) && step.key?("run")

          errors << "#{path}: shell execution on pull_request_target requires independent isolation"
        end
      end
    end
    errors
  end

  def self.git(*args)
    stdout, _stderr, status = Open3.capture3("git", *args)
    raise ArgumentError, "git inspection failed" unless status.success?

    stdout
  end

  def self.main(args)
    base, head, *trusted_environments = args
    raise ArgumentError, "expected base and head commit SHAs" unless [base, head].all? { |sha| sha&.match?(/\A[0-9a-f]{40}(?:[0-9a-f]{24})?\z/) }

    paths = git("diff", "--name-only", "--no-renames", "-z", base, head, "--").split("\0")
    base_workflows = git("ls-tree", "-r", "--name-only", "-z", base, "--", ".github/workflows").split("\0").grep(/\.ya?ml\z/)
    workflows = git("ls-tree", "-r", "--name-only", "-z", head, "--", ".github/workflows").split("\0").grep(/\.ya?ml\z/)
    errors = []
    (base_workflows - workflows).each { |path| errors << "#{path}: existing workflow removed" }
    REQUIRED_JOBS.each_key { |path| errors << "#{path}: required workflow missing" unless workflows.include?(path) }
    workflows.each do |path|
      old = base_workflows.include?(path) ? git("show", "#{base}:#{path}") : nil
      errors.concat(validate(path, git("show", "#{head}:#{path}"), old, trusted_environments))
    end
    puts JSON.generate({ "owner_tap" => owner_tap?(paths), "errors" => errors })
    errors.empty? ? 0 : 1
  rescue ArgumentError, Psych::Exception
    warn "Unable to evaluate workflow invariants; refusing the change."
    1
  end
end

exit FactoryWorkflowInvariants.main(ARGV) if $PROGRAM_NAME == __FILE__
