# frozen_string_literal: true

require "yaml"

module FactoryModels
  ALLOWED = {
    "high" => {
      "gh_aw" => ["gpt-6.2-astra", "claude-opus-5.5?effort=high"],
      "api" => ["gpt-6.2-astra"]
    },
    "mid" => {
      "gh_aw" => ["gpt-6.2-sol", "claude-sonnet-5.5", "claude-opus-5.5?effort=medium"],
      "api" => ["gpt-6.2-sol", "claude-sonnet-5.5"]
    }
  }.freeze
  FLOORS = {
    "planner" => "high", "threat_detection" => "high",
    "implementer" => "mid", "implementer_sensitive" => "high", "dependabot" => "mid"
  }.freeze

  def self.load(path)
    config = YAML.safe_load_file(path, aliases: false)
    raise ArgumentError, "invalid model configuration" unless config.is_a?(Hash) &&
      config.keys.sort == %w[roles tiers] && config["tiers"].is_a?(Hash) &&
      config["tiers"].keys.sort == ALLOWED.keys.sort && config["roles"].is_a?(Hash) &&
      config["roles"].keys.sort == FLOORS.keys.sort

    ALLOWED.each do |tier, fields|
      values = config["tiers"][tier]
      raise ArgumentError, "invalid model tier" unless values.is_a?(Hash) && values.keys.sort == fields.keys.sort

      fields.each do |field, allowed|
        raise ArgumentError, "model outside allowed tiers" unless allowed.include?(values[field])
      end
    end
    FLOORS.each do |role, floor|
      tier = config["roles"][role]
      raise ArgumentError, "invalid model role" unless ALLOWED.key?(tier) && (floor != "high" || tier == "high")
    end
    config
  end

  def self.for_role(config, role, field)
    config.fetch("tiers").fetch(config.fetch("roles").fetch(role)).fetch(field)
  end

  def self.frontmatter(text)
    match = text.match(/\A---\s*\n(.*?)\n---\s*(?:\n|\z)/m)
    raise ArgumentError, "missing frontmatter" unless match

    value = YAML.safe_load(match[1], aliases: false)
    raise ArgumentError, "invalid frontmatter" unless value.is_a?(Hash)

    value
  end

  def self.validate_workflow(config, path, text)
    data = frontmatter(text)
    engine = data["engine"]
    model = engine.is_a?(Hash) ? engine["model"] : data["model"]
    raise ArgumentError, "ambiguous model" if engine.is_a?(Hash) && data.key?("model")
    allowed = config["tiers"].values.map { |tier| tier.fetch("gh_aw") }
    raise ArgumentError, "unpinned workflow model" unless allowed.include?(model)
    raise ArgumentError, "model routing must be disabled" unless data["model-routing"] == false
    raise ArgumentError, "model lists are not supported" if data.key?("models")

    if path == "factory-planner.md" && model != for_role(config, "planner", "gh_aw")
      raise ArgumentError, "planner model differs from policy"
    end
    return unless data.key?("safe-outputs")

    detector = data.dig("safe-outputs", "threat-detection")
    unless detector.is_a?(Hash) && detector["model"] == for_role(config, "threat_detection", "gh_aw") &&
        !detector.key?("engine")
      raise ArgumentError, "unpinned threat detector"
    end
  end

  def self.validate_agent(config, text)
    model = frontmatter(text)["model"]
    selected = model.is_a?(Array) ? model : [model]
    allowed = config["tiers"].values.flat_map(&:values).uniq
    raise ArgumentError, "unpinned agent model" if selected.empty? || selected.any? { |value| !allowed.include?(value) }
  end
end

if $PROGRAM_NAME == __FILE__
  begin
    config = FactoryModels.load(ARGV.fetch(0))
    puts FactoryModels.for_role(config, ARGV.fetch(1), ARGV.fetch(2))
  rescue ArgumentError, KeyError, Psych::Exception, Errno::ENOENT
    warn "Invalid factory model policy."
    exit 1
  end
end
